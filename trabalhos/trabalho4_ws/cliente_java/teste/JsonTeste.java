import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Testes do leitor/escritor de JSON. Executar: java -cp out JsonTeste */
public class JsonTeste {
    static int falhas = 0;

    static void conferir(boolean condicao, String texto) {
        System.out.println((condicao ? "ok     " : "FALHOU ") + texto);
        if (!condicao) falhas++;
    }

    static boolean rejeita(String json) {
        try {
            Json.ler(json);
            return false;
        } catch (IllegalArgumentException e) {
            return true;
        }
    }

    public static void main(String[] args) {
        Map<String, Object> obj = ClienteApi.mapa(Json.ler(
            "{\"id\":\"ab12\",\"administrador\":false,\"n\":42,\"p\":66.67,\"x\":null,"
            + "\"pessoa\":{\"nome\":\"Jo\\u00e3o \\\"J\\\"\",\"ja_votou\":true},"
            + "\"lista\":[1,2,{\"a\":[]}]}"));
        conferir("ab12".equals(obj.get("id")), "texto");
        conferir(Boolean.FALSE.equals(obj.get("administrador")), "booleano");
        conferir(Long.valueOf(42).equals(obj.get("n")), "inteiro vira Long");
        conferir(Double.valueOf(66.67).equals(obj.get("p")), "decimal vira Double");
        conferir(obj.containsKey("x") && obj.get("x") == null, "nulo");
        conferir("João \"J\"".equals(ClienteApi.mapa(obj.get("pessoa")).get("nome")), "escapes e \\u00e3");
        conferir(((List<?>) obj.get("lista")).size() == 3, "lista aninhada");

        Map<String, Object> saida = new LinkedHashMap<>();
        saida.put("login", "kleyton");
        saida.put("numero", 13);
        saida.put("ok", true);
        saida.put("texto", "linha1\nlinha2\t\"aspas\" \\ barra á");
        String json = Json.escrever(saida);
        Map<String, Object> volta = ClienteApi.mapa(Json.ler(json));
        conferir(saida.get("texto").equals(volta.get("texto")), "ida e volta com caracteres especiais");
        conferir(Long.valueOf(13).equals(volta.get("numero")), "ida e volta de numero");
        conferir(json.startsWith("{\"login\":\"kleyton\""), "ordem dos campos preservada");

        conferir(Json.ler("[]") instanceof List<?> l && l.isEmpty(), "lista vazia");
        conferir(Json.ler("  {}  ") instanceof Map<?, ?> m && m.isEmpty(), "objeto vazio com espacos");
        conferir(Json.ler("-3.5e2").equals(Double.valueOf(-350.0)), "numero com expoente");

        for (String ruim : new String[] {"{", "[1,", "{\"a\" 1}", "{\"a\":1,}x", "\"aberto", "tru", "{\"a\":1} lixo", ""}) {
            conferir(rejeita(ruim), "rejeita JSON invalido: " + ruim);
        }

        System.out.println(falhas == 0 ? "\nTodos os testes passaram." : "\n" + falhas + " falha(s).");
        if (falhas > 0) System.exit(1);
    }
}
