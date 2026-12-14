-- Modelo de dados do sistema do Ferro-Velho Umarizal
-- Valores em dinheiro são guardados em centavos (INTEGER) para evitar erros de arredondamento.

CREATE TABLE IF NOT EXISTS pessoa (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    nome     TEXT NOT NULL,
    cpf      TEXT UNIQUE,           -- somente dígitos; opcional
    telefone TEXT
);

-- Pilar 1: entrada de dinheiro (venda)
CREATE TABLE IF NOT EXISTS entrada (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    data        TEXT NOT NULL,      -- AAAA-MM-DD
    pessoa_id   INTEGER REFERENCES pessoa(id),
    descricao   TEXT,
    valor_total INTEGER NOT NULL CHECK (valor_total > 0)
);

-- Pagamentos de cada venda (o que falta pagar = devedores)
CREATE TABLE IF NOT EXISTS pagamento (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    entrada_id INTEGER NOT NULL REFERENCES entrada(id),
    data       TEXT NOT NULL,
    valor      INTEGER NOT NULL CHECK (valor > 0)
);

-- Pilar 2: saída de dinheiro (gastos)
CREATE TABLE IF NOT EXISTS saida (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    data      TEXT NOT NULL,
    categoria TEXT NOT NULL,
    descricao TEXT,
    valor     INTEGER NOT NULL CHECK (valor > 0)
);

-- Pilar 3: compra de material de quem vai vender para o ferro-velho
CREATE TABLE IF NOT EXISTS compra_material (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    data        TEXT NOT NULL,
    material    TEXT NOT NULL,
    peso_g      INTEGER NOT NULL CHECK (peso_g > 0),     -- peso em gramas
    preco_kg    INTEGER NOT NULL CHECK (preco_kg >= 0),  -- centavos por kg
    valor_total INTEGER NOT NULL CHECK (valor_total >= 0),
    fornecedor  TEXT
);

CREATE INDEX IF NOT EXISTS idx_entrada_data ON entrada(data);
CREATE INDEX IF NOT EXISTS idx_pagamento_entrada ON pagamento(entrada_id);
CREATE INDEX IF NOT EXISTS idx_saida_data ON saida(data);
CREATE INDEX IF NOT EXISTS idx_compra_data ON compra_material(data);
