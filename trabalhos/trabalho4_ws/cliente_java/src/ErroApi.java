/** Erro devolvido pela API (status HTTP + mensagem) ou falha de conexao (status 0). */
class ErroApi extends RuntimeException {
    private static final long serialVersionUID = 1L;

    final int status;

    ErroApi(int status, String mensagem) {
        super(mensagem);
        this.status = status;
    }
}
