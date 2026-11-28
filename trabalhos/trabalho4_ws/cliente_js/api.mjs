export class ErroApi extends Error {
  constructor(status, mensagem) {
    super(mensagem);
    this.status = status;
  }
}

export class ClienteApi {
  constructor(urlBase = "http://127.0.0.1:8400") {
    this.urlBase = urlBase.replace(/\/+$/, "");
    this.sessao = null;
    this.token = null;
  }

  async #requisitar(metodo, caminho, { corpo, autenticado = true } = {}) {
    const cabecalhos = { Accept: "application/json" };
    if (corpo !== undefined) cabecalhos["Content-Type"] = "application/json";
    if (autenticado && this.token) cabecalhos["Authorization"] = `Bearer ${this.token}`;

    let resposta;
    try {
      resposta = await fetch(this.urlBase + caminho, {
        method: metodo,
        headers: cabecalhos,
        body: corpo === undefined ? undefined : JSON.stringify(corpo),
      });
    } catch (erro) {
      throw new ErroApi(0, `Servidor inacessivel em ${this.urlBase}`);
    }

    if (resposta.status === 204) return null;
    const dados = await resposta.json().catch(() => ({}));
    if (!resposta.ok) throw new ErroApi(resposta.status, dados.erro ?? resposta.statusText);
    return dados;
  }

  saude() {
    return this.#requisitar("GET", "/saude", { autenticado: false });
  }

  async entrar(login, senha) {
    const sessao = await this.#requisitar("POST", "/sessoes", {
      corpo: { login, senha },
      autenticado: false,
    });
    this.token = sessao.token;
    this.sessao = sessao;
    return sessao;
  }

  async sair() {
    if (!this.sessao) return;
    await this.#requisitar("DELETE", this.sessao.links.self);
    this.sessao = null;
  }

  verSessao() {
    return this.#requisitar("GET", this.sessao.links.self);
  }

  votar(numeroCandidato) {
    return this.#requisitar("POST", this.sessao.links.voto, {
      corpo: { numero_candidato: numeroCandidato },
    });
  }

  async jaVotou() {
    return (await this.#requisitar("GET", this.sessao.links.voto)).ja_votou;
  }

  candidatos() {
    return this.#requisitar("GET", "/candidatos");
  }

  candidato(numero) {
    return this.#requisitar("GET", `/candidatos/${numero}`);
  }

  apuracao() {
    return this.#requisitar("GET", "/apuracao");
  }

  prazo() {
    return this.#requisitar("GET", "/prazo");
  }

  notas(desde = 0) {
    return this.#requisitar("GET", `/notas?desde=${desde}`);
  }

  adicionarCandidato(numero, nome, partido = "SEM PARTIDO") {
    return this.#requisitar("POST", "/candidatos", { corpo: { numero, nome, partido } });
  }

  removerCandidato(numero) {
    return this.#requisitar("DELETE", `/candidatos/${numero}`);
  }

  publicarNota(tipo, mensagem) {
    return this.#requisitar("POST", "/notas", { corpo: { tipo, mensagem } });
  }
}
