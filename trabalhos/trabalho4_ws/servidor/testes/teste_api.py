import threading
import time
import unittest

from fastapi.testclient import TestClient

from app.api import criar_api
from app.dominio import Administrador, Candidato, Eleitor, Pessoa, Voto
from app.servicos import Conflito, ServicoVotacao, aplicacao_de_exemplo

class BaseApi(unittest.TestCase):
    duracao = 300

    def setUp(self):
        self.http = TestClient(criar_api(aplicacao_de_exemplo(self.duracao)))

    def entrar(self, login: str, senha: str):
        resposta = self.http.post("/sessoes", json={"login": login, "senha": senha})
        self.assertEqual(resposta.status_code, 201, resposta.text)
        dados = resposta.json()
        return dados["id"], {"Authorization": f"Bearer {dados['token']}"}

class TesteAutenticacao(BaseApi):
    def teste_login_cria_sessao_com_location_e_token(self):
        resposta = self.http.post("/sessoes", json={"login": "kleyton", "senha": "123"})
        dados = resposta.json()
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(resposta.headers["location"], f"/sessoes/{dados['id']}")
        self.assertTrue(dados["token"])
        self.assertFalse(dados["administrador"])
        self.assertEqual(dados["pessoa"]["tipo"], "ELEITOR")
        self.assertEqual(dados["links"]["voto"], f"/sessoes/{dados['id']}/voto")

    def teste_a_senha_nunca_volta_na_resposta(self):
        dados = self.http.post("/sessoes", json={"login": "kleyton", "senha": "123"}).json()
        self.assertNotIn("senha", dados["pessoa"])
        self.assertNotIn('"123"', str(dados))

    def teste_senha_errada_e_login_inexistente_dao_401(self):
        for login, senha in [("kleyton", "errada"), ("fantasma", "123")]:
            resposta = self.http.post("/sessoes", json={"login": login, "senha": senha})
            self.assertEqual(resposta.status_code, 401)
            self.assertEqual(resposta.headers["www-authenticate"], "Bearer")
            self.assertIn("erro", resposta.json())

    def teste_rotas_protegidas_exigem_token(self):
        for caminho in ["/candidatos", "/apuracao", "/prazo", "/notas"]:
            self.assertEqual(self.http.get(caminho).status_code, 401, caminho)
        resposta = self.http.get("/candidatos", headers={"Authorization": "Bearer lixo"})
        self.assertEqual(resposta.status_code, 401)

    def teste_logout_invalida_o_token(self):
        sessao_id, cabecalho = self.entrar("kleyton", "123")
        self.assertEqual(self.http.delete(f"/sessoes/{sessao_id}", headers=cabecalho).status_code, 204)
        self.assertEqual(self.http.get("/candidatos", headers=cabecalho).status_code, 401)

class TesteSessaoPorReferencia(BaseApi):
    def teste_sessao_e_um_recurso_com_identidade_propria(self):
        sessao_id, cabecalho = self.entrar("mariana", "123")
        resposta = self.http.get(f"/sessoes/{sessao_id}", headers=cabecalho)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json()["pessoa"]["login"], "mariana")
        self.assertNotIn("token", resposta.json())

    def teste_nao_se_usa_a_sessao_de_outro_usuario(self):
        id_kleyton, _ = self.entrar("kleyton", "123")
        _, cabecalho_mariana = self.entrar("mariana", "123")
        resposta = self.http.post(f"/sessoes/{id_kleyton}/voto",
                                  json={"numero_candidato": 13}, headers=cabecalho_mariana)
        self.assertEqual(resposta.status_code, 403)
        _, cabecalho_k = self.entrar("kleyton", "123")
        self.assertFalse(self.http.get("/apuracao", headers=cabecalho_k).json()["total_de_votos"])

    def teste_a_operacao_executa_no_servidor_sobre_o_objeto_da_sessao(self):
        sessao_id, cabecalho = self.entrar("kleyton", "123")
        self.assertFalse(self.http.get(f"/sessoes/{sessao_id}/voto", headers=cabecalho).json()["ja_votou"])
        self.http.post(f"/sessoes/{sessao_id}/voto", json={"numero_candidato": 13}, headers=cabecalho)
        self.assertTrue(self.http.get(f"/sessoes/{sessao_id}/voto", headers=cabecalho).json()["ja_votou"])

        novo_id, novo_cabecalho = self.entrar("kleyton", "123")
        self.assertNotEqual(novo_id, sessao_id)
        self.assertTrue(self.http.get(f"/sessoes/{novo_id}/voto", headers=novo_cabecalho).json()["ja_votou"])

class TesteDadosPorValor(BaseApi):
    def teste_alterar_a_copia_nao_altera_o_servidor(self):
        _, cabecalho = self.entrar("kleyton", "123")
        copia = self.http.get("/candidatos", headers=cabecalho).json()
        copia[0]["votos"] = 9999
        copia[0]["nome"] = "Adulterado"

        de_novo = self.http.get("/candidatos", headers=cabecalho).json()
        self.assertEqual(de_novo[0]["votos"], 0)
        self.assertEqual(de_novo[0]["nome"], "Ana Ribeiro")

    def teste_candidatos_vem_ordenados_por_numero(self):
        _, cabecalho = self.entrar("kleyton", "123")
        numeros = [c["numero"] for c in self.http.get("/candidatos", headers=cabecalho).json()]
        self.assertEqual(numeros, sorted(numeros))

    def teste_um_candidato_so(self):
        _, cabecalho = self.entrar("kleyton", "123")
        self.assertEqual(self.http.get("/candidatos/22", headers=cabecalho).json()["nome"], "Bruno Castro")
        self.assertEqual(self.http.get("/candidatos/1", headers=cabecalho).status_code, 404)

class TesteVotacao(BaseApi):
    def teste_voto_valido(self):
        sessao_id, cabecalho = self.entrar("kleyton", "123")
        resposta = self.http.post(f"/sessoes/{sessao_id}/voto",
                                  json={"numero_candidato": 13}, headers=cabecalho)
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(resposta.json()["candidato"], "Ana Ribeiro")
        self.assertNotIn("kleyton", str(resposta.json()))

    def teste_eleitor_nao_vota_duas_vezes(self):
        sessao_id, cabecalho = self.entrar("kleyton", "123")
        url = f"/sessoes/{sessao_id}/voto"
        self.assertEqual(self.http.post(url, json={"numero_candidato": 13}, headers=cabecalho).status_code, 201)
        resposta = self.http.post(url, json={"numero_candidato": 22}, headers=cabecalho)
        self.assertEqual(resposta.status_code, 409)
        self.assertIn("ja votou", resposta.json()["erro"])

    def teste_candidato_inexistente(self):
        sessao_id, cabecalho = self.entrar("kleyton", "123")
        resposta = self.http.post(f"/sessoes/{sessao_id}/voto",
                                  json={"numero_candidato": 1}, headers=cabecalho)
        self.assertEqual(resposta.status_code, 404)
        self.assertFalse(self.http.get(f"/sessoes/{sessao_id}/voto", headers=cabecalho).json()["ja_votou"])

    def teste_administrador_nao_vota(self):
        sessao_id, cabecalho = self.entrar("admin", "admin")
        resposta = self.http.post(f"/sessoes/{sessao_id}/voto",
                                  json={"numero_candidato": 13}, headers=cabecalho)
        self.assertEqual(resposta.status_code, 403)

    def teste_apuracao(self):
        for login, candidato in [("kleyton", 13), ("mariana", 13), ("joao", 22)]:
            sessao_id, cabecalho = self.entrar(login, "123")
            self.http.post(f"/sessoes/{sessao_id}/voto",
                           json={"numero_candidato": candidato}, headers=cabecalho)
        apuracao = self.http.get("/apuracao", headers=cabecalho).json()
        self.assertEqual(apuracao["total_de_votos"], 3)
        self.assertEqual(apuracao["vencedor"]["nome"], "Ana Ribeiro")
        linhas = {l["numero"]: l for l in apuracao["resultado"]}
        self.assertEqual(linhas[13]["votos"], 2)
        self.assertEqual(linhas[13]["percentual"], 66.67)
        self.assertFalse(apuracao["encerrada"])

    def teste_apuracao_sem_votos_nao_tem_vencedor(self):
        _, cabecalho = self.entrar("kleyton", "123")
        apuracao = self.http.get("/apuracao", headers=cabecalho).json()
        self.assertIsNone(apuracao["vencedor"])

    def teste_prazo(self):
        _, cabecalho = self.entrar("kleyton", "123")
        prazo = self.http.get("/prazo", headers=cabecalho).json()
        self.assertGreater(prazo["segundos_restantes"], 0)
        self.assertFalse(prazo["encerrada"])

class TestePrazoEncerrado(BaseApi):
    duracao = 0

    def teste_urna_fechada_recusa_voto(self):
        sessao_id, cabecalho = self.entrar("kleyton", "123")
        self.assertTrue(self.http.get("/prazo", headers=cabecalho).json()["encerrada"])
        resposta = self.http.post(f"/sessoes/{sessao_id}/voto",
                                  json={"numero_candidato": 13}, headers=cabecalho)
        self.assertEqual(resposta.status_code, 409)
        self.assertIn("encerrado", resposta.json()["erro"])

class TesteAdministracao(BaseApi):
    def teste_admin_adiciona_candidato_e_o_painel_avisa(self):
        _, cabecalho = self.entrar("admin", "admin")
        resposta = self.http.post("/candidatos", headers=cabecalho,
                                  json={"numero": 77, "nome": "Dani Lopes", "partido": "PARTIDO D"})
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(resposta.headers["location"], "/candidatos/77")
        self.assertEqual(self.http.get("/candidatos/77", headers=cabecalho).json()["partido"], "PARTIDO D")

        notas = self.http.get("/notas", headers=cabecalho).json()
        self.assertEqual(notas[-1]["tipo"], "ATUALIZACAO")
        self.assertIn("Dani Lopes", notas[-1]["mensagem"])

    def teste_numero_repetido_da_409(self):
        _, cabecalho = self.entrar("admin", "admin")
        resposta = self.http.post("/candidatos", json={"numero": 13, "nome": "Outro"}, headers=cabecalho)
        self.assertEqual(resposta.status_code, 409)

    def teste_eleitor_nao_administra(self):
        _, cabecalho = self.entrar("kleyton", "123")
        self.assertEqual(self.http.post("/candidatos", json={"numero": 5, "nome": "X"},
                                        headers=cabecalho).status_code, 403)
        self.assertEqual(self.http.delete("/candidatos/13", headers=cabecalho).status_code, 403)
        self.assertEqual(self.http.post("/notas", json={"tipo": "ALERTA", "mensagem": "x"},
                                        headers=cabecalho).status_code, 403)

    def teste_remover_candidato(self):
        _, cabecalho = self.entrar("admin", "admin")
        removido = self.http.delete("/candidatos/45", headers=cabecalho)
        self.assertEqual(removido.status_code, 200)
        self.assertEqual(removido.json()["nome"], "Carla Menezes")
        self.assertEqual(self.http.get("/candidatos/45", headers=cabecalho).status_code, 404)
        self.assertEqual(self.http.delete("/candidatos/45", headers=cabecalho).status_code, 404)

    def teste_notas_com_cursor(self):
        _, cabecalho_admin = self.entrar("admin", "admin")
        _, cabecalho_eleitor = self.entrar("kleyton", "123")
        for texto in ["um", "dois", "tres"]:
            self.http.post("/notas", json={"tipo": "NOTIFICACAO", "mensagem": texto}, headers=cabecalho_admin)

        todas = self.http.get("/notas", headers=cabecalho_eleitor).json()
        self.assertEqual([n["id"] for n in todas], [1, 2, 3])
        novas = self.http.get("/notas?desde=2", headers=cabecalho_eleitor).json()
        self.assertEqual([n["id"] for n in novas], [3])
        self.assertIn("tres", novas[0]["mensagem"])
        self.assertEqual(self.http.get("/notas?desde=3", headers=cabecalho_eleitor).json(), [])

class TesteValidacao(BaseApi):
    def teste_tipo_de_nota_invalido(self):
        _, cabecalho = self.entrar("admin", "admin")
        resposta = self.http.post("/notas", json={"tipo": "SPAM", "mensagem": "x"}, headers=cabecalho)
        self.assertEqual(resposta.status_code, 422)
        self.assertIn("Tipo invalido", resposta.json()["erro"])

    def teste_corpo_incompleto_ou_com_tipo_errado(self):
        resposta = self.http.post("/sessoes", json={"login": "kleyton"})
        self.assertEqual(resposta.status_code, 422)
        self.assertTrue(resposta.json()["erro"].startswith("Requisicao invalida"))

        _, cabecalho = self.entrar("admin", "admin")
        self.assertEqual(self.http.post("/candidatos", json={"numero": "abc", "nome": "x"},
                                        headers=cabecalho).status_code, 422)
        self.assertEqual(self.http.post("/candidatos", json={"numero": 5, "nome": ""},
                                        headers=cabecalho).status_code, 422)
        self.assertEqual(self.http.post("/candidatos", json={"numero": -1, "nome": "x"},
                                        headers=cabecalho).status_code, 422)

    def teste_rota_inexistente_tem_corpo_padronizado(self):
        resposta = self.http.get("/nao-existe")
        self.assertEqual(resposta.status_code, 404)
        self.assertIn("erro", resposta.json())

class EleitorComLatencia(Eleitor):
    def __getattribute__(self, nome):
        valor = super().__getattribute__(nome)
        if nome == "ja_votou":
            time.sleep(0.002)
        return valor

class TesteModeloDeDominio(unittest.TestCase):
    def teste_heranca(self):
        self.assertTrue(issubclass(Eleitor, Pessoa))
        self.assertTrue(issubclass(Administrador, Pessoa))

    def teste_agregacao(self):
        eleitor = Eleitor(nome="A", login="a", senha="1", titulo="9")
        candidato = Candidato(numero=1, nome="C")
        voto = Voto(eleitor=eleitor, candidato=candidato)
        self.assertIs(voto.eleitor, eleitor)
        self.assertIs(voto.candidato, candidato)

    def teste_dois_votos_simultaneos_do_mesmo_eleitor_contam_uma_vez(self):
        urna = ServicoVotacao(300)
        urna.adicionar_candidato(1, "A", "X")
        eleitor = EleitorComLatencia(nome="E", login="e", senha="1", titulo="1")
        resultados = []

        def votar():
            try:
                urna.registrar_voto(eleitor, 1)
                resultados.append("ok")
            except Conflito:
                resultados.append("recusado")

        threads = [threading.Thread(target=votar) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(resultados.count("ok"), 1)
        self.assertEqual(urna.candidato(1).votos, 1)

if __name__ == "__main__":
    unittest.main()
