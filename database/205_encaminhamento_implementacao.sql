BEGIN;

CREATE TABLE IF NOT EXISTS demandas.encaminhamento_implementacao (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    demanda_codigo TEXT NOT NULL UNIQUE,
    demanda_nome TEXT NOT NULL,
    rodada_codigo TEXT NOT NULL,
    rodada_nome TEXT NOT NULL,
    assinatura_resultados TEXT NOT NULL,
    referencia_aval TEXT NOT NULL CHECK (length(btrim(referencia_aval)) BETWEEN 1 AND 300),
    responsavel_id UUID NOT NULL,
    responsavel_nome TEXT NOT NULL,
    remetente_id UUID NOT NULL,
    remetente_nome TEXT NOT NULL,
    enviado_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_encaminhamento_responsavel
    ON demandas.encaminhamento_implementacao (responsavel_id, enviado_em DESC);

COMMENT ON TABLE demandas.encaminhamento_implementacao IS
    'Encaminhamentos de demandas com aval de implementação, entregues na caixa do responsável do SICARD.';

COMMIT;
