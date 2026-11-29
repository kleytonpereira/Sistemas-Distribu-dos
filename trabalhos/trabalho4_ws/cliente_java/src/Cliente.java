import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.List;
import java.util.Map;
import java.util.Scanner;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/** Cliente Java da API de votacao: menu interativo (eleitor ou administrador) e modo --demo. */
public class Cliente {
    private static final String MENU_ELEITOR = """

            [1] listar candidatos   [2] votar   [3] apuracao parcial
            [4] ja votei?           [5] notas do painel            [0] sair""";

    private static final String MENU_ADMIN = """

            [1] adicionar candidato   [2] remover candidato   [3] publicar nota
            [4] listar candidatos     [5] apuracao            [6] notas do painel
            [0] sair""";

    private static final DateTimeFormatter HORA = DateTimeFormatter.ofPattern("HH:mm:ss")
            .withZone(ZoneId.systemDefault());

    private static String formatarNota(Map<String, Object> nota) {
        long instante = ((Number) nota.get("timestamp")).longValue();
        return "[" + HORA.format(Instant.ofEpochSecond(instante)) + "] <" + nota.get("tipo") + "> "
                + nota.get("mensagem");
    }

    private static void mostrarCandidatos(List<Map<String, Object>> lista) {
        for (Map<String, Object> c : lista) {
            System.out.printf("  %3d - %s (%s) | %s voto(s)%n",
                    ((Number) c.get("numero")).intValue(), c.get("nome"), c.get("partido"), c.get("votos"));
        }
    }

    private static void mostrarApuracao(Map<String, Object> apuracao) {
        for (Map<String, Object> l : ClienteApi.lista(apuracao.get("resultado"))) {
            System.out.printf("  %3d %-16s %3d voto(s)  %s%%%n",
                    ((Number) l.get("numero")).intValue(), l.get("nome"),
                    ((Number) l.get("votos")).intValue(), l.get("percentual"));
        }
        Map<String, Object> vencedor = apuracao.get("vencedor") == null ? null
                : ClienteApi.mapa(apuracao.get("vencedor"));
        System.out.printf("  total: %s | encerrada: %s | vencedor: %s%n", apuracao.get("total_de_votos"),
                Boolean.TRUE.equals(apuracao.get("encerrada")) ? "sim" : "nao",
                vencedor == null ? "—" : vencedor.get("nome"));
    }

    public static void main(String[] args) {
        String url = System.getenv().getOrDefault("API_URL", "http://127.0.0.1:8400");
        boolean demo = false;
        String login = null;
        String senha = null;
        for (int i = 0; i < args.length; i++) {
            if (args[i].equals("--demo")) demo = true;
            else if (args[i].equals("--url") && i + 1 < args.length) url = args[++i];
            else if (login == null) login = args[i];
            else senha = args[i];
        }

        try {
            if (demo) {
                System.exit(new Demonstracao(url).executar() == 0 ? 0 : 1);
            } else {
                interativo(new ClienteApi(url), login != null ? login : "kleyton",
                        senha != null ? senha : "123");
            }
        } catch (ErroApi e) {
            System.err.println("Falha: " + e.getMessage());
            System.exit(1);
        }
    }

    private static void interativo(ClienteApi api, String login, String senha) {
        Map<String, Object> sessao = api.entrar(login, senha);
        boolean admin = Boolean.TRUE.equals(sessao.get("administrador"));
        System.out.println("Logado como " + ClienteApi.mapa(sessao.get("pessoa")).get("nome")
                + " (" + (admin ? "ADMIN" : "ELEITOR") + ").");
        System.out.println("Sessao: " + ClienteApi.mapa(sessao.get("links")).get("self"));
        System.out.println("Prazo restante: " + api.prazo().get("segundos_restantes") + "s");

        long[] ultimaNota = {0};
        for (Map<String, Object> nota : api.notas(0)) {
            ultimaNota[0] = Math.max(ultimaNota[0], ((Number) nota.get("id")).longValue());
        }
        ScheduledExecutorService verificador = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "verificador-de-notas");
            t.setDaemon(true);
            return t;
        });
        verificador.scheduleWithFixedDelay(() -> {
            try {
                for (Map<String, Object> nota : api.notas(ultimaNota[0])) {
                    ultimaNota[0] = ((Number) nota.get("id")).longValue();
                    System.out.print("\n  >>> " + formatarNota(nota) + "\n> ");
                }
            } catch (RuntimeException e) {
                // o proximo ciclo tenta de novo
            }
        }, 2, 2, TimeUnit.SECONDS);

        Scanner entrada = new Scanner(System.in);
        try {
            while (true) {
                System.out.println(admin ? MENU_ADMIN : MENU_ELEITOR);
                System.out.print("> ");
                if (!entrada.hasNextLine()) break;
                String escolha = entrada.nextLine().trim();
                try {
                    if (escolha.equals("0")) {
                        break;
                    } else if (admin && escolha.equals("1")) {
                        int numero = Integer.parseInt(ler(entrada, "numero: "));
                        String nome = ler(entrada, "nome: ");
                        String partido = ler(entrada, "partido: ");
                        Map<String, Object> c = api.adicionarCandidato(numero, nome,
                                partido.isEmpty() ? "SEM PARTIDO" : partido);
                        System.out.println("  " + c.get("nome") + " adicionado.");
                    } else if (admin && escolha.equals("2")) {
                        Map<String, Object> c = api.removerCandidato(Integer.parseInt(ler(entrada, "numero: ")));
                        System.out.println("  " + c.get("nome") + " removido.");
                    } else if (admin && escolha.equals("3")) {
                        System.out.println("  tipos: NOTIFICACAO | ALERTA | ATUALIZACAO");
                        String tipo = ler(entrada, "  tipo: ").toUpperCase();
                        String mensagem = ler(entrada, "  mensagem: ");
                        if (!mensagem.isEmpty()) {
                            Map<String, Object> nota = api.publicarNota(tipo.isEmpty() ? "NOTIFICACAO" : tipo, mensagem);
                            System.out.println("  Nota #" + nota.get("id") + " publicada.");
                        }
                    } else if (escolha.equals("1") || (admin && escolha.equals("4"))) {
                        mostrarCandidatos(api.candidatos());
                        System.out.println("  prazo restante: " + api.prazo().get("segundos_restantes") + "s");
                    } else if (escolha.equals("2")) {
                        int numero = Integer.parseInt(ler(entrada, "numero do candidato: "));
                        Map<String, Object> voto = api.votar(numero);
                        System.out.println("  Voto registrado em " + voto.get("numero_candidato")
                                + " (" + voto.get("candidato") + "). Obrigado!");
                    } else if (escolha.equals("3") || (admin && escolha.equals("5"))) {
                        mostrarApuracao(api.apuracao());
                    } else if (escolha.equals("4")) {
                        System.out.println("  ja votei? " + (api.jaVotou() ? "sim" : "nao"));
                    } else if ((!admin && escolha.equals("5")) || (admin && escolha.equals("6"))) {
                        for (Map<String, Object> nota : api.notas(0)) System.out.println("  " + formatarNota(nota));
                    } else {
                        System.out.println("  opcao invalida.");
                    }
                } catch (ErroApi e) {
                    System.out.println("  ERRO " + (e.status == 0 ? "" : e.status) + ": " + e.getMessage());
                } catch (NumberFormatException e) {
                    System.out.println("  numero invalido.");
                }
            }
        } finally {
            verificador.shutdownNow();
            try {
                api.sair();
            } catch (ErroApi e) {
                // sessao ja encerrada ou servidor fora do ar
            }
            System.out.println("Cliente encerrado.");
        }
    }

    private static String ler(Scanner entrada, String pergunta) {
        System.out.print(pergunta);
        return entrada.hasNextLine() ? entrada.nextLine().trim() : "";
    }
}
