import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Acesso a API de votacao (HTTP + JSON). Uma instancia representa um usuario. */
class ClienteApi {
    private final HttpClient http = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofSeconds(5)).build();
    private final String urlBase;
    private String token;
    private Map<String, Object> sessao;

    ClienteApi(String urlBase) {
        this.urlBase = urlBase.replaceAll("/+$", "");
    }

    String token() { return token; }
    void usarToken(String token) { this.token = token; }
    Map<String, Object> sessao() { return sessao; }

    @SuppressWarnings("unchecked")
    static Map<String, Object> mapa(Object valor) { return (Map<String, Object>) valor; }

    @SuppressWarnings("unchecked")
    static List<Map<String, Object>> lista(Object valor) { return (List<Map<String, Object>>) valor; }

    private String link(String nome) {
        return (String) mapa(sessao.get("links")).get(nome);
    }

    private Object requisitar(String metodo, String caminho, Object corpo, boolean autenticado) {
        HttpRequest.Builder pedido = HttpRequest.newBuilder(URI.create(urlBase + caminho))
                .timeout(Duration.ofSeconds(10))
                .header("Accept", "application/json");
        if (autenticado && token != null) pedido.header("Authorization", "Bearer " + token);
        if (corpo == null) {
            pedido.method(metodo, HttpRequest.BodyPublishers.noBody());
        } else {
            pedido.header("Content-Type", "application/json");
            pedido.method(metodo, HttpRequest.BodyPublishers.ofString(Json.escrever(corpo)));
        }

        HttpResponse<String> resposta;
        try {
            resposta = http.send(pedido.build(), HttpResponse.BodyHandlers.ofString());
        } catch (IOException e) {
            throw new ErroApi(0, "Servidor inacessivel em " + urlBase);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new ErroApi(0, "Requisicao interrompida");
        }

        if (resposta.statusCode() == 204) return null;
        Object dados = resposta.body().isBlank() ? new LinkedHashMap<String, Object>()
                                                 : Json.ler(resposta.body());
        if (resposta.statusCode() >= 400) {
            Object erro = dados instanceof Map<?, ?> m ? m.get("erro") : null;
            throw new ErroApi(resposta.statusCode(), erro != null ? erro.toString() : "erro HTTP");
        }
        return dados;
    }

    Map<String, Object> saude() {
        return mapa(requisitar("GET", "/saude", null, false));
    }

    Map<String, Object> entrar(String login, String senha) {
        Map<String, Object> corpo = new LinkedHashMap<>();
        corpo.put("login", login);
        corpo.put("senha", senha);
        sessao = mapa(requisitar("POST", "/sessoes", corpo, false));
        token = (String) sessao.get("token");
        return sessao;
    }

    void sair() {
        if (sessao == null) return;
        requisitar("DELETE", link("self"), null, true);
        sessao = null;
    }

    Map<String, Object> votar(int numeroCandidato) {
        Map<String, Object> corpo = new LinkedHashMap<>();
        corpo.put("numero_candidato", numeroCandidato);
        return mapa(requisitar("POST", link("voto"), corpo, true));
    }

    boolean jaVotou() {
        return Boolean.TRUE.equals(mapa(requisitar("GET", link("voto"), null, true)).get("ja_votou"));
    }

    List<Map<String, Object>> candidatos() {
        return lista(requisitar("GET", "/candidatos", null, true));
    }

    Map<String, Object> apuracao() {
        return mapa(requisitar("GET", "/apuracao", null, true));
    }

    Map<String, Object> prazo() {
        return mapa(requisitar("GET", "/prazo", null, true));
    }

    List<Map<String, Object>> notas(long desde) {
        return lista(requisitar("GET", "/notas?desde=" + desde, null, true));
    }

    Map<String, Object> adicionarCandidato(int numero, String nome, String partido) {
        Map<String, Object> corpo = new LinkedHashMap<>();
        corpo.put("numero", numero);
        corpo.put("nome", nome);
        corpo.put("partido", partido);
        return mapa(requisitar("POST", "/candidatos", corpo, true));
    }

    Map<String, Object> removerCandidato(int numero) {
        return mapa(requisitar("DELETE", "/candidatos/" + numero, null, true));
    }

    Map<String, Object> publicarNota(String tipo, String mensagem) {
        Map<String, Object> corpo = new LinkedHashMap<>();
        corpo.put("tipo", tipo);
        corpo.put("mensagem", mensagem);
        return mapa(requisitar("POST", "/notas", corpo, true));
    }
}
