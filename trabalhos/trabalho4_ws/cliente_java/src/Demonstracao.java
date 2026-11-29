import java.util.Map;
import java.util.function.Supplier;

/** Roteiro automatico: administrador (Java) prepara a eleicao e um eleitor vota. */
class Demonstracao {
    private final String url;
    private int falhas = 0;

    Demonstracao(String url) {
        this.url = url;
    }

    private static void titulo(String texto) {
        System.out.println("\n\u001b[1;34m=== " + texto + " ===\u001b[0m");
    }

    private void conferir(boolean condicao, String texto) {
        System.out.println("  " + (condicao ? "ok  " : "FALHOU") + " " + texto);
        if (!condicao) falhas++;
    }

    private void esperarErro(Supplier<?> chamada, int status, String texto) {
        try {
            chamada.get();
            conferir(false, texto + " (esperava erro " + status + ", mas passou)");
        } catch (ErroApi e) {
            conferir(e.status == status, texto + " -> " + e.status + " " + e.getMessage());
        }
    }

    int executar() {
        titulo("Cliente Java " + Runtime.version().feature() + " -> " + url);
        ClienteApi admin = new ClienteApi(url);
        System.out.println("  servidor respondeu: " + Json.escrever(admin.saude()));

        titulo("Administrador faz login (sessao = referencia a um objeto do servidor)");
        Map<String, Object> sessao = admin.entrar("admin", "admin");
        System.out.println("  sessao: " + ClienteApi.mapa(sessao.get("links")).get("self"));
        System.out.println("  quem sou: " + ClienteApi.mapa(sessao.get("pessoa")).get("nome")
                + " (" + ClienteApi.mapa(sessao.get("pessoa")).get("tipo") + ")");
        conferir(Boolean.TRUE.equals(sessao.get("administrador")), "o servidor reconheceu o perfil de administrador");

        titulo("Administracao: adicionar candidato e publicar nota (POST)");
        try {
            Map<String, Object> novo = admin.adicionarCandidato(77, "Dani Lopes", "PARTIDO D");
            conferir("Dani Lopes".equals(novo.get("nome")), "candidato 77 criado");
        } catch (ErroApi e) {
            conferir(e.status == 409, "candidato 77 ja existia (" + e.getMessage() + ")");
        }
        Map<String, Object> nota = admin.publicarNota("ALERTA", "Votacao em andamento: nota publicada pelo cliente Java.");
        System.out.println("  nota #" + nota.get("id") + ": " + nota.get("mensagem"));

        titulo("Candidato temporario: criar e remover (DELETE)");
        admin.adicionarCandidato(88, "Temporario", "-");
        Map<String, Object> removido = admin.removerCandidato(88);
        conferir("Temporario".equals(removido.get("nome")), "candidato 88 removido e devolvido por valor");
        esperarErro(() -> admin.removerCandidato(88), 404, "remover de novo da 404");

        titulo("Validacao e permissoes");
        esperarErro(() -> admin.publicarNota("SPAM", "x"), 422, "tipo de nota invalido");
        esperarErro(() -> admin.adicionarCandidato(13, "Repetido", "-"), 409, "numero de candidato repetido");
        esperarErro(() -> admin.votar(13), 403, "administrador nao vota");

        titulo("Outro usuario (eleitor joao) abre a propria sessao e vota no candidato 77");
        ClienteApi joao = new ClienteApi(url);
        joao.entrar("joao", "123");
        System.out.println("  sessao do joao: " + ClienteApi.mapa(joao.sessao().get("links")).get("self"));
        if (!joao.jaVotou()) {
            Map<String, Object> voto = joao.votar(77);
            conferir("Dani Lopes".equals(voto.get("candidato")), "voto registrado em " + voto.get("candidato"));
        } else {
            System.out.println("  joao ja tinha votado nesta execucao do servidor");
        }
        esperarErro(() -> joao.votar(13), 409, "segundo voto e' recusado");

        titulo("Apuracao vista pelo administrador");
        Map<String, Object> apuracao = admin.apuracao();
        for (Map<String, Object> l : ClienteApi.lista(apuracao.get("resultado"))) {
            System.out.printf("  %3d %-16s %3d voto(s)  %s%%%n", ((Number) l.get("numero")).intValue(),
                    l.get("nome"), ((Number) l.get("votos")).intValue(), l.get("percentual"));
        }
        conferir(((Number) apuracao.get("total_de_votos")).intValue() >= 1, "ha ao menos um voto apurado");

        titulo("Notas com cursor (?desde=): so' o que e' novo");
        int total = admin.notas(0).size();
        long ultimo = ((Number) admin.notas(0).get(total - 1).get("id")).longValue();
        conferir(admin.notas(ultimo).isEmpty(), "nada novo depois da nota #" + ultimo + " (" + total + " no total)");

        titulo("Encerrando as sessoes");
        joao.sair();
        admin.sair();
        esperarErro(() -> admin.candidatos(), 401, "token do administrador deixou de valer");

        if (falhas == 0) {
            System.out.println("\n\u001b[1;32mDemonstracao Java: tudo conforme o esperado.\u001b[0m");
        } else {
            System.out.println("\n\u001b[1;31m" + falhas + " verificacao(oes) falharam.\u001b[0m");
        }
        return falhas;
    }
}
