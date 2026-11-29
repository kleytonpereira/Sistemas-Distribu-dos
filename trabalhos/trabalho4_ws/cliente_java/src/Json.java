import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Leitor e escritor de JSON minimos (objetos, listas, textos, numeros, booleanos e nulo). */
final class Json {
    private Json() {}

    static Object ler(String texto) {
        Leitor leitor = new Leitor(texto);
        Object valor = leitor.valor();
        leitor.pularEspacos();
        if (!leitor.fim()) throw leitor.erro("conteudo apos o fim do JSON");
        return valor;
    }

    static String escrever(Object valor) {
        StringBuilder saida = new StringBuilder();
        escrever(valor, saida);
        return saida.toString();
    }

    private static void escrever(Object valor, StringBuilder saida) {
        if (valor == null) {
            saida.append("null");
        } else if (valor instanceof String texto) {
            escreverTexto(texto, saida);
        } else if (valor instanceof Number || valor instanceof Boolean) {
            saida.append(valor);
        } else if (valor instanceof Map<?, ?> mapa) {
            saida.append('{');
            boolean primeiro = true;
            for (Map.Entry<?, ?> entrada : mapa.entrySet()) {
                if (!primeiro) saida.append(',');
                primeiro = false;
                escreverTexto(String.valueOf(entrada.getKey()), saida);
                saida.append(':');
                escrever(entrada.getValue(), saida);
            }
            saida.append('}');
        } else if (valor instanceof List<?> lista) {
            saida.append('[');
            for (int i = 0; i < lista.size(); i++) {
                if (i > 0) saida.append(',');
                escrever(lista.get(i), saida);
            }
            saida.append(']');
        } else {
            throw new IllegalArgumentException("Tipo nao suportado em JSON: " + valor.getClass());
        }
    }

    private static void escreverTexto(String texto, StringBuilder saida) {
        saida.append('"');
        for (int i = 0; i < texto.length(); i++) {
            char c = texto.charAt(i);
            switch (c) {
                case '"' -> saida.append("\\\"");
                case '\\' -> saida.append("\\\\");
                case '\n' -> saida.append("\\n");
                case '\r' -> saida.append("\\r");
                case '\t' -> saida.append("\\t");
                default -> {
                    if (c < 0x20) saida.append(String.format("\\u%04x", (int) c));
                    else saida.append(c);
                }
            }
        }
        saida.append('"');
    }

    private static final class Leitor {
        private final String texto;
        private int pos = 0;

        Leitor(String texto) {
            this.texto = texto;
        }

        boolean fim() {
            return pos >= texto.length();
        }

        void pularEspacos() {
            while (!fim() && Character.isWhitespace(texto.charAt(pos))) pos++;
        }

        IllegalArgumentException erro(String motivo) {
            return new IllegalArgumentException("JSON invalido na posicao " + pos + ": " + motivo);
        }

        Object valor() {
            pularEspacos();
            if (fim()) throw erro("fim inesperado");
            char c = texto.charAt(pos);
            if (c == '{') return objeto();
            if (c == '[') return lista();
            if (c == '"') return texto();
            if (texto.startsWith("true", pos)) { pos += 4; return Boolean.TRUE; }
            if (texto.startsWith("false", pos)) { pos += 5; return Boolean.FALSE; }
            if (texto.startsWith("null", pos)) { pos += 4; return null; }
            return numero();
        }

        private Map<String, Object> objeto() {
            Map<String, Object> mapa = new LinkedHashMap<>();
            pos++;
            pularEspacos();
            if (!fim() && texto.charAt(pos) == '}') { pos++; return mapa; }
            while (true) {
                pularEspacos();
                if (fim() || texto.charAt(pos) != '"') throw erro("esperava o nome de um campo");
                String chave = texto();
                pularEspacos();
                if (fim() || texto.charAt(pos) != ':') throw erro("esperava ':'");
                pos++;
                mapa.put(chave, valor());
                pularEspacos();
                if (fim()) throw erro("objeto nao fechado");
                char c = texto.charAt(pos++);
                if (c == '}') return mapa;
                if (c != ',') throw erro("esperava ',' ou '}'");
            }
        }

        private List<Object> lista() {
            List<Object> itens = new ArrayList<>();
            pos++;
            pularEspacos();
            if (!fim() && texto.charAt(pos) == ']') { pos++; return itens; }
            while (true) {
                itens.add(valor());
                pularEspacos();
                if (fim()) throw erro("lista nao fechada");
                char c = texto.charAt(pos++);
                if (c == ']') return itens;
                if (c != ',') throw erro("esperava ',' ou ']'");
            }
        }

        private String texto() {
            StringBuilder saida = new StringBuilder();
            pos++;
            while (true) {
                if (fim()) throw erro("texto nao fechado");
                char c = texto.charAt(pos++);
                if (c == '"') return saida.toString();
                if (c != '\\') { saida.append(c); continue; }
                if (fim()) throw erro("escape incompleto");
                char e = texto.charAt(pos++);
                switch (e) {
                    case '"' -> saida.append('"');
                    case '\\' -> saida.append('\\');
                    case '/' -> saida.append('/');
                    case 'b' -> saida.append('\b');
                    case 'f' -> saida.append('\f');
                    case 'n' -> saida.append('\n');
                    case 'r' -> saida.append('\r');
                    case 't' -> saida.append('\t');
                    case 'u' -> {
                        if (pos + 4 > texto.length()) throw erro("\\u incompleto");
                        saida.append((char) Integer.parseInt(texto.substring(pos, pos + 4), 16));
                        pos += 4;
                    }
                    default -> throw erro("escape desconhecido: \\" + e);
                }
            }
        }

        private Object numero() {
            int inicio = pos;
            while (!fim() && "+-0123456789.eE".indexOf(texto.charAt(pos)) >= 0) pos++;
            String bruto = texto.substring(inicio, pos);
            if (bruto.isEmpty()) throw erro("valor inesperado");
            try {
                if (bruto.contains(".") || bruto.contains("e") || bruto.contains("E")) {
                    return Double.valueOf(bruto);
                }
                return Long.valueOf(bruto);
            } catch (NumberFormatException e) {
                throw erro("numero invalido: " + bruto);
            }
        }
    }
}
