import { createInterface } from "node:readline/promises";
import { ClienteApi, ErroApi } from "./api.mjs";

const MENU_ELEITOR = `
[1] listar candidatos   [2] votar   [3] apuracao parcial
[4] ja votei?           [5] notas do painel            [0] sair`;

const MENU_ADMIN = `
[1] adicionar candidato   [2] remover candidato   [3] publicar nota
[4] listar candidatos     [5] apuracao            [6] notas do painel
[0] sair`;

function opcoes(argv) {
  const posicionais = [];
  const flags = { url: process.env.API_URL ?? "http://127.0.0.1:8400", demo: false };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--demo") flags.demo = true;
    else if (argv[i] === "--url") flags.url = argv[++i];
    else posicionais.push(argv[i]);
  }
  return { flags, login: posicionais[0], senha: posicionais[1] };
}

function mostrarCandidatos(lista) {
  for (const c of lista) {
    console.log(`  ${String(c.numero).padStart(3)} - ${c.nome} (${c.partido}) | ${c.votos} voto(s)`);
  }
}

function mostrarApuracao(a) {
  for (const l of a.resultado) {
    console.log(`  ${String(l.numero).padStart(3)} ${l.nome.padEnd(16)} ` +
                `${String(l.votos).padStart(3)} voto(s)  ${l.percentual}%`);
  }
  console.log(`  total: ${a.total_de_votos} | encerrada: ${a.encerrada ? "sim" : "nao"} | ` +
              `vencedor: ${a.vencedor ? a.vencedor.nome : "—"}`);
}

function formatarNota(n) {
  const hora = new Date(n.timestamp * 1000).toLocaleTimeString("pt-BR");
  return `[${hora}] <${n.tipo}> ${n.mensagem}`;
}

async function modoInterativo(api, login, senha) {
  const sessao = await api.entrar(login, senha);
  const admin = sessao.administrador;
  console.log(`Logado como ${sessao.pessoa.nome} (${admin ? "ADMIN" : "ELEITOR"}).`);
  console.log(`Sessao: ${sessao.links.self}`);
  console.log(`Prazo restante: ${(await api.prazo()).segundos_restantes}s`);

  const rl = createInterface({ input: process.stdin, output: process.stdout });
  const linhas = rl[Symbol.asyncIterator]();
  let ultimaNota = 0;

  const verificarNotas = async () => {
    try {
      for (const nota of await api.notas(ultimaNota)) {
        ultimaNota = nota.id;
        process.stdout.write(`\n  >>> ${formatarNota(nota)}\n> `);
      }
    } catch { /* o proximo ciclo tenta de novo */ }
  };
  ultimaNota = (await api.notas(0)).reduce((m, n) => Math.max(m, n.id), 0);
  const ciclo = setInterval(verificarNotas, 2000);

  const perguntar = async (texto) => {
    rl.setPrompt(texto);
    rl.prompt();
    const { value, done } = await linhas.next();
    return done ? null : value;
  };
  const ler = async (texto) => ((await perguntar(texto)) ?? "").trim();

  try {
    while (true) {
      console.log(admin ? MENU_ADMIN : MENU_ELEITOR);
      const bruto = await perguntar("> ");
      if (bruto === null) break;
      const escolha = bruto.trim();
      try {
        if (escolha === "0") break;
        else if (escolha === "1" && admin) {
          const numero = Number((await ler("numero: ")));
          const nome = (await ler("nome: "));
          const partido = (await ler("partido: ")) || "SEM PARTIDO";
          const c = await api.adicionarCandidato(numero, nome, partido);
          console.log(`  ${c.nome} adicionado.`);
        } else if (escolha === "2" && admin) {
          const c = await api.removerCandidato(Number((await ler("numero: "))));
          console.log(`  ${c.nome} removido.`);
        } else if (escolha === "3" && admin) {
          console.log("  tipos: NOTIFICACAO | ALERTA | ATUALIZACAO");
          const tipo = ((await ler("  tipo: ")) || "NOTIFICACAO").toUpperCase();
          const mensagem = (await ler("  mensagem: "));
          if (mensagem) console.log(`  Nota #${(await api.publicarNota(tipo, mensagem)).id} publicada.`);
        } else if (escolha === "1" || (escolha === "4" && admin)) {
          mostrarCandidatos(await api.candidatos());
          console.log(`  prazo restante: ${(await api.prazo()).segundos_restantes}s`);
        } else if (escolha === "2") {
          const numero = Number((await ler("numero do candidato: ")));
          const voto = await api.votar(numero);
          console.log(`  Voto registrado em ${voto.numero_candidato} (${voto.candidato}). Obrigado!`);
        } else if (escolha === "3" || (escolha === "5" && admin)) {
          mostrarApuracao(await api.apuracao());
        } else if (escolha === "4") {
          console.log("  ja votei?", (await api.jaVotou()) ? "sim" : "nao");
        } else if ((escolha === "5" && !admin) || (escolha === "6" && admin)) {
          for (const n of await api.notas(0)) console.log(`  ${formatarNota(n)}`);
        } else {
          console.log("  opcao invalida.");
        }
      } catch (erro) {
        if (erro instanceof ErroApi) console.log(`  ERRO ${erro.status || ""}: ${erro.message}`);
        else throw erro;
      }
      console.log();
    }
  } finally {
    clearInterval(ciclo);
    rl.close();
    await api.sair().catch(() => {});
    console.log("Cliente encerrado.");
  }
}

async function modoDemonstracao(url, login = "mariana", senha = "123") {
  let falhas = 0;
  const titulo = (t) => console.log(`\n\x1b[1;34m=== ${t} ===\x1b[0m`);
  const conferir = (condicao, texto) => {
    console.log(`  ${condicao ? "ok " : "FALHOU"} ${texto}`);
    if (!condicao) falhas++;
  };
  const esperarErro = async (promessa, status, texto) => {
    try {
      await promessa;
      conferir(false, `${texto} (esperava erro ${status}, mas passou)`);
    } catch (erro) {
      conferir(erro instanceof ErroApi && erro.status === status,
               `${texto} -> ${erro.status} ${erro.message}`);
    }
  };

  const api = new ClienteApi(url);
  titulo(`Cliente JavaScript (Node ${process.versions.node}) -> ${url}`);
  const saude = await api.saude();
  console.log(`  servidor respondeu: ${JSON.stringify(saude)}`);

  titulo("Sessao: o login devolve uma REFERENCIA (URI) a um objeto do servidor");
  const sessao = await api.entrar(login, senha);
  console.log(`  sessao: ${sessao.links.self}  (token de ${sessao.token.length} caracteres)`);
  console.log(`  quem sou: ${sessao.pessoa.nome} (${sessao.pessoa.tipo})`);
  conferir(sessao.links.self === `/sessoes/${sessao.id}`, "a sessao tem identidade propria no servidor");

  titulo("PASSAGEM POR VALOR: alterar a copia nao muda o servidor");
  const copia = await api.candidatos();
  console.log(`  antes no cliente : ${copia[0].nome} com ${copia[0].votos} voto(s)`);
  copia[0].votos = 9999;
  const original = (await api.candidatos())[0];
  console.log(`  alterado local   : ${copia[0].votos} voto(s)`);
  console.log(`  no servidor      : ${original.votos} voto(s)`);
  conferir(original.votos !== 9999, "o servidor nao foi afetado pela copia");

  titulo("PASSAGEM POR REFERENCIA: votar pela sessao executa no servidor");
  const alvo = copia.find((c) => c.numero === 13) ?? copia[0];
  const jaVotou = await api.jaVotou();
  if (!jaVotou) {
    const voto = await api.votar(alvo.numero);
    console.log(`  POST ${sessao.links.voto} -> ${voto.candidato}`);
    conferir((await api.jaVotou()) === true, "ja_votou virou true no objeto da sessao");
  }
  await esperarErro(api.votar(alvo.numero), 409, "segundo voto e' recusado");
  await esperarErro(api.votar(12345), 404, "candidato inexistente");

  titulo("Apuracao (por valor)");
  mostrarApuracao(await api.apuracao());

  titulo("Notas do painel (publicadas por qualquer cliente, inclusive o de outra linguagem)");
  const notas = await api.notas(0);
  for (const n of notas) console.log(`  ${formatarNota(n)}`);
  console.log(`  ${notas.length} nota(s) no painel`);

  titulo("Seguranca");
  await esperarErro(api.adicionarCandidato(88, "Intruso"), 403, "eleitor nao administra");
  await esperarErro(api.publicarNota("ALERTA", "x"), 403, "eleitor nao publica nota");
  await esperarErro(new ClienteApi(url).candidatos(), 401, "sem token nao entra");
  const token = api.token;
  await api.sair();
  const reaproveitado = new ClienteApi(url);
  reaproveitado.token = token;
  await esperarErro(reaproveitado.candidatos(), 401, "token de sessao encerrada nao vale mais");

  console.log(falhas === 0 ? "\n\x1b[1;32mDemonstracao JavaScript: tudo conforme o esperado.\x1b[0m"
                           : `\n\x1b[1;31m${falhas} verificacao(oes) falharam.\x1b[0m`);
  return falhas;
}

async function main() {
  const { flags, login, senha } = opcoes(process.argv.slice(2));
  try {
    if (flags.demo) {
      process.exitCode = (await modoDemonstracao(flags.url, login, senha)) === 0 ? 0 : 1;
    } else {
      await modoInterativo(new ClienteApi(flags.url), login ?? "kleyton", senha ?? "123");
    }
  } catch (erro) {
    if (erro instanceof ErroApi) {
      console.error(`Falha: ${erro.message}`);
      process.exitCode = 1;
    } else {
      throw erro;
    }
  }
}

main();
