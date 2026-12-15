# Sistema do Ferro-Velho Umarizal

Atividade Extensionista II – CST em Banco de Dados (UNINTER)
Autor: Daniel Toledo Curcio – RU 4822894
ODS 08 – Trabalho decente e crescimento econômico

Sistema web simples e minimalista para substituir o caderno de controle do Ferro-Velho Umarizal
(Jardim Umarizal, Campo Limpo, São Paulo). Feito em **Python + Flask + SQLite**, sem necessidade
de internet nem de instalar um servidor de banco de dados.

## Funcionalidades (4 pilares)

| Pilar | O que faz |
|---|---|
| **Entradas de dinheiro** | Registra vendas com valor, nome e CPF (opcionais) do cliente, e se pagou tudo ou ficou devendo |
| **Saídas de dinheiro** | Registra gastos por categoria (transporte, equipamentos, alimentação, manutenção, outros) |
| **Compras de material** | Registra material comprado de quem vem vender: peso, preço por kg e total calculado sozinho |
| **Devedores** | Lista automática de quem deve, desde quando e quanto falta; permite registrar recebimentos |

Todas as listas têm filtro por período e busca por nome/descrição, para resolver a dificuldade de
localizar informações antigas no caderno. A tela inicial mostra o resumo do mês, com destaque de
**lucro ou prejuízo do mês** e um **gráfico de evolução diária** (entradas em verde; saídas + compras
de material em vermelho). Ao passar o mouse no gráfico, aparece o lucro ou prejuízo de cada dia.

Cada lançamento (entrada, saída ou compra) pode ser **editado** ou **excluído** pelos botões
da própria lista; a exclusão pede confirmação antes. Ao editar uma venda fiada, é possível corrigir
o valor total e o quanto já foi pago, e a lista de devedores se atualiza sozinha.

## Como executar

Requisito: Python 3.10 ou superior.

```bash
git clone <link deste repositório>
cd <pasta do repositório>
pip install -r requirements.txt
python app.py
```

Abra no navegador: http://127.0.0.1:5000

O banco `ferro_velho.db` é criado automaticamente na primeira execução.
Para acessar pelo celular na mesma rede Wi-Fi, execute com `FERRO_HOST=0.0.0.0` e use o IP do computador.

## Testes

```bash
pip install pytest
python -m pytest
```

## Modelo de dados

Veja `schema.sql`. Tabelas: `pessoa`, `entrada`, `pagamento`, `saida`, `compra_material`.
Os devedores não são uma tabela digitada à mão: são calculados pela diferença entre o valor
da venda (`entrada`) e a soma dos `pagamento`s. Valores em dinheiro são guardados em centavos.

## Desenho Universal e LGPD

- Letras grandes, alto contraste, botões grandes e poucos campos (princípios intuitivo e baixo esforço).
- Mensagens de erro claras e validações de CPF, datas e valores (tolerância ao erro).
- O CPF é opcional, aceita só os 11 dígitos, é validado e exibido de forma parcialmente oculta na tela (LGPD).
