import os
import sys
import tempfile

# usa um banco temporário para não mexer nos dados reais
os.environ["FERRO_DB"] = os.path.join(tempfile.mkdtemp(), "teste.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as sistema  # noqa: E402

client = sistema.app.test_client()
CPF_OK = "529.982.247-25"


def devedores_no_banco():
    with sistema.app.app_context():
        return sistema.lista_devedores(sistema.get_db())


def test_paginas_abrem():
    for url in ["/", "/entradas", "/saidas", "/compras", "/devedores",
                "/entradas/nova", "/saidas/nova", "/compras/nova"]:
        assert client.get(url).status_code == 200


def test_cpf_invalido_e_rejeitado():
    r = client.post("/entradas/nova", data={
        "data": "2026-12-01", "valor_total": "100", "nome": "Ana", "cpf": "111.111.111-11",
        "pagamento": "total"})
    assert r.status_code == 400 and b"CPF inv" in r.data


def test_fiado_cria_devedor_e_pagamento_quita():
    r = client.post("/entradas/nova", data={
        "data": "2026-11-01", "valor_total": "1.500,00", "nome": "Carlos", "cpf": CPF_OK,
        "descricao": "Sucata", "pagamento": "fiado", "valor_pago": "500"})
    assert r.status_code == 302
    page = client.get("/devedores").data.decode()
    assert "Carlos" in page and "R$ 1.000,00" in page and "01/11/2026" in page
    assert CPF_OK not in page  # CPF aparece mascarado

    dev = devedores_no_banco()
    assert len(dev) == 1 and dev[0]["saldo"] == 100000
    client.post(f"/devedores/{dev[0]['id']}/pagar", data={"valor": "1000,00"})
    assert "Ninguém está devendo" in client.get("/devedores").data.decode()


def test_pagamento_maior_que_divida_e_recusado():
    client.post("/entradas/nova", data={
        "data": "2026-12-02", "valor_total": "200", "nome": "Beto",
        "pagamento": "fiado", "valor_pago": ""})
    dev = [d for d in devedores_no_banco()
           if d["nome"] == "Beto"][0]
    client.post(f"/devedores/{dev['id']}/pagar", data={"valor": "999"})
    dev2 = [d for d in devedores_no_banco()
            if d["nome"] == "Beto"][0]
    assert dev2["saldo"] == 20000


def test_fiado_exige_nome():
    r = client.post("/entradas/nova", data={
        "data": "2026-12-02", "valor_total": "50", "pagamento": "fiado"})
    assert r.status_code == 400


def test_saida_e_compra_com_total_calculado():
    assert client.post("/saidas/nova", data={
        "data": "2026-12-03", "categoria": "Transporte", "valor": "80,50"}).status_code == 302
    assert client.post("/compras/nova", data={
        "data": "2026-12-03", "material": "Cobre", "peso": "12,5", "preco_kg": "30,00"
    }).status_code == 302
    page = client.get("/compras").data.decode()
    assert "12,5 kg" in page and "R$ 375,00" in page


def test_filtro_por_nome():
    page = client.get("/entradas?q=Carlos").data.decode()
    assert "Carlos" in page and "Beto" not in page


def test_resumo_do_mes_calcula_saldo():
    assert client.get("/").status_code == 200


def test_cpf_com_numeros_a_mais_e_rejeitado():
    r = client.post("/entradas/nova", data={
        "data": "2026-12-01", "valor_total": "100", "nome": "Ana", "cpf": "529.982.247-251",
        "pagamento": "total"})
    assert r.status_code == 400 and b"exatamente 11" in r.data


def test_grafico_do_mes_aparece():
    from datetime import date
    hoje = date.today().isoformat()
    client.post("/entradas/nova", data={"data": hoje, "valor_total": "300",
                                        "pagamento": "total"})
    client.post("/saidas/nova", data={"data": hoje, "valor": "50", "categoria": "Outros"})
    client.post("/compras/nova", data={"data": hoje, "material": "Ferro",
                                       "peso": "10", "preco_kg": "2"})
    page = client.get("/").get_data(as_text=True)
    assert 'class="linha verde"' in page and 'class="linha vermelho"' in page
    with sistema.app.app_context():
        g = sistema.grafico_mes(sistema.get_db(), date.today())
    assert g["total_e"] >= 30000 and g["total_s"] >= 7000


def test_resultado_do_dia_e_destaque_do_mes():
    from datetime import date
    with sistema.app.app_context():
        g = sistema.grafico_mes(sistema.get_db(), date.today())
    hoje = g["dias"][date.today().day - 1]
    assert hoje["resultado"] == hoje["entradas"] - hoje["saidas"]
    page = client.get("/").get_data(as_text=True)
    assert "faixa-dia" in page and "do dia" in page
    assert ("Lucro do mês" in page) or ("Prejuízo do mês" in page) or ("Resultado do mês" in page)


def _um(sql):
    with sistema.app.app_context():
        return sistema.get_db().execute(sql).fetchone()


def test_editar_e_excluir_saida():
    client.post("/saidas/nova", data={"data": "2026-12-02", "categoria": "Transporte",
                                      "valor": "50,00", "descricao": "teste editar"})
    sid = _um("SELECT id FROM saida WHERE descricao='teste editar'")["id"]
    assert b"50,00" in client.get(f"/saidas/{sid}/editar").data
    r = client.post(f"/saidas/{sid}/editar", data={"data": "2026-12-03", "categoria": "Outros",
                                                   "valor": "75,50", "descricao": "editada"})
    assert r.status_code == 302
    linha = _um(f"SELECT * FROM saida WHERE id={sid}")
    assert linha["valor"] == 7550 and linha["categoria"] == "Outros"
    # valor inválido não altera nada
    assert client.post(f"/saidas/{sid}/editar", data={"data": "2026-12-03", "categoria": "Outros",
                                                      "valor": "0"}).status_code == 400
    client.post(f"/saidas/{sid}/excluir")
    assert _um(f"SELECT * FROM saida WHERE id={sid}") is None


def test_editar_e_excluir_compra():
    client.post("/compras/nova", data={"data": "2026-12-02", "material": "Cobre",
                                       "peso": "10", "preco_kg": "20", "fornecedor": "Zé editar"})
    cid = _um("SELECT id FROM compra_material WHERE fornecedor='Zé editar'")["id"]
    client.post(f"/compras/{cid}/editar", data={"data": "2026-12-02", "material": "Cobre",
                                                "peso": "12,5", "preco_kg": "20", "fornecedor": "Zé"})
    linha = _um(f"SELECT * FROM compra_material WHERE id={cid}")
    assert linha["peso_g"] == 12500 and linha["valor_total"] == 25000   # recalculou o total
    client.post(f"/compras/{cid}/excluir")
    assert _um(f"SELECT * FROM compra_material WHERE id={cid}") is None


def test_editar_e_excluir_entrada_fiada():
    client.post("/entradas/nova", data={"data": "2026-12-02", "valor_total": "100", "nome": "Beto Edit",
                                        "pagamento": "fiado", "valor_pago": "30"})
    eid = _um("SELECT e.id FROM entrada e JOIN pessoa p ON p.id=e.pessoa_id "
              "WHERE p.nome='Beto Edit'")["id"]
    assert any(d["id"] == eid and d["saldo"] == 7000 for d in devedores_no_banco())
    # sobe o total para 150 e o pago para 100: falta 50
    client.post(f"/entradas/{eid}/editar", data={"data": "2026-12-02", "valor_total": "150",
                                                 "nome": "Beto Edit", "valor_pago": "100"})
    assert any(d["id"] == eid and d["saldo"] == 5000 for d in devedores_no_banco())
    # pago maior que o total é recusado
    assert client.post(f"/entradas/{eid}/editar", data={"data": "2026-12-02", "valor_total": "150",
                                                        "nome": "Beto Edit", "valor_pago": "200"}).status_code == 400
    # quitar tudo
    client.post(f"/entradas/{eid}/editar", data={"data": "2026-12-02", "valor_total": "150",
                                                 "nome": "Beto Edit", "valor_pago": "150"})
    assert not any(d["id"] == eid for d in devedores_no_banco())
    client.post(f"/entradas/{eid}/excluir")
    assert _um(f"SELECT * FROM entrada WHERE id={eid}") is None
    assert _um(f"SELECT * FROM pagamento WHERE entrada_id={eid}") is None


def test_listas_mostram_botoes_e_id_inexistente():
    client.post("/saidas/nova", data={"data": "2026-12-02", "categoria": "Outros", "valor": "5"})
    assert b"Excluir" in client.get("/saidas").data
    assert client.get("/saidas/99999/editar").status_code == 302
