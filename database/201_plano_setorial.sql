-- 201 — Planos setoriais (nível entre o plano geral e o programa).
--
-- demandas.plano_setorial é a tabela de domínio consumida pelo cadastro, pela
-- tabela de demandas e pelos painéis. Cada plano setorial pertence a um plano
-- geral (demandas.plano, ex.: PLANO-PLI). O programa passa a ter um plano
-- setorial opcional, que precisa pertencer ao mesmo plano geral do programa.
-- Classificação de origem: aba «Programas (2)», itens de classe «Plano», da
-- planilha Projetos_p_SICARD_PLI_Modelo_Matriz_Criterios_Premissas_SLT.
BEGIN;

CREATE TABLE IF NOT EXISTS demandas.plano_setorial (
    codigo              varchar(40) PRIMARY KEY,
    nome                text        NOT NULL,
    sigla               varchar(40) NOT NULL DEFAULT '',
    plano_geral_codigo  varchar     NOT NULL
        REFERENCES demandas.plano (codigo) ON UPDATE CASCADE ON DELETE RESTRICT,
    descricao           text        NOT NULL DEFAULT '',
    fonte               text        NOT NULL DEFAULT '',
    ativo               boolean     NOT NULL DEFAULT true,
    ordem               integer     NOT NULL DEFAULT 0,
    criado_em           timestamptz NOT NULL DEFAULT now(),
    atualizado_em       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_plano_setorial_nome UNIQUE (plano_geral_codigo, nome)
);

COMMENT ON TABLE demandas.plano_setorial IS
    'Domínio de planos setoriais. Nível entre o plano geral (demandas.plano) e o programa.';
COMMENT ON COLUMN demandas.plano_setorial.plano_geral_codigo IS
    'Plano geral ao qual o plano setorial pertence (demandas.plano.codigo).';

INSERT INTO demandas.plano_setorial (codigo, nome, sigla, plano_geral_codigo, fonte, ordem) VALUES
    ('PS-RODOVIARIO',  'Plano Rodoviário Paulista',                                      '',       'PLANO-PLI', 'Planilha Programas (2), classe Plano', 1),
    ('PS-FERROVIARIO', 'Plano Estratégico Ferroviário',                                  'PEF-SP', 'PLANO-PLI', 'Planilha Programas (2), classe Plano; SEMIL, Fórum PLI SP (planos setoriais)', 2),
    ('PS-SHORTLINES',  'Plano de Shortlines e Plataformas Logísticas',                   '',       'PLANO-PLI', 'Planilha Programas (2), classe Plano', 3),
    ('PS-DUTOVIARIO',  'Plano Estratégico Dutoviário',                                   '',       'PLANO-PLI', 'Planilha Programas (2), classe Plano', 4),
    ('PS-PORTUARIO',   'Plano Estratégico Portuário',                                    '',       'PLANO-PLI', 'Planilha Programas (2), classe Plano', 5),
    ('PS-HIDROVIARIO', 'Plano Estratégico Hidroviário',                                  '',       'PLANO-PLI', 'Planilha Programas (2), classe Plano; SEMIL, Fórum PLI SP (planos setoriais)', 6),
    ('PS-APOIO-CARGA', 'Plano de Áreas de Descanso, Bolsões e Pátios para Caminhões',    '',       'PLANO-PLI', 'Planilha Programas (2), classe Plano', 7)
ON CONFLICT (codigo) DO NOTHING;

ALTER TABLE demandas.programa
    ADD COLUMN IF NOT EXISTS plano_setorial_codigo varchar(40)
        REFERENCES demandas.plano_setorial (codigo) ON UPDATE CASCADE ON DELETE RESTRICT;
CREATE INDEX IF NOT EXISTS idx_programa_plano_setorial ON demandas.programa (plano_setorial_codigo);

-- Programa: o plano setorial pertence ao plano geral do programa; sentinela não tem.
CREATE OR REPLACE FUNCTION demandas.fn_programa_valida_plano_setorial()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_geral varchar;
    v_plano varchar;
BEGIN
    IF NEW.plano_setorial_codigo IS NULL THEN
        RETURN NEW;
    END IF;
    IF NEW.sentinela THEN
        RAISE EXCEPTION 'Programa sentinela não tem plano setorial.' USING ERRCODE = 'check_violation';
    END IF;
    SELECT plano_geral_codigo INTO v_geral FROM demandas.plano_setorial WHERE codigo = NEW.plano_setorial_codigo;
    SELECT codigo INTO v_plano FROM demandas.plano WHERE id = NEW.plano_id;
    IF v_geral IS DISTINCT FROM v_plano THEN
        RAISE EXCEPTION 'Plano setorial % pertence ao plano geral %, e o programa % ao plano %.',
            NEW.plano_setorial_codigo, v_geral, NEW.codigo, v_plano USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_programa_valida_plano_setorial ON demandas.programa;
CREATE TRIGGER trg_programa_valida_plano_setorial
    BEFORE INSERT OR UPDATE OF plano_setorial_codigo, plano_id, sentinela ON demandas.programa
    FOR EACH ROW EXECUTE FUNCTION demandas.fn_programa_valida_plano_setorial();

-- Plano setorial: não troca de plano geral enquanto tiver programas vinculados.
CREATE OR REPLACE FUNCTION demandas.fn_plano_setorial_valida_geral()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.atualizado_em := now();
    IF NEW.plano_geral_codigo IS DISTINCT FROM OLD.plano_geral_codigo
       AND EXISTS (SELECT 1 FROM demandas.programa WHERE plano_setorial_codigo = NEW.codigo) THEN
        RAISE EXCEPTION 'Plano setorial % tem programas vinculados; desvincule-os antes de trocar o plano geral.',
            NEW.codigo USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_plano_setorial_valida_geral ON demandas.plano_setorial;
CREATE TRIGGER trg_plano_setorial_valida_geral
    BEFORE UPDATE ON demandas.plano_setorial
    FOR EACH ROW EXECUTE FUNCTION demandas.fn_plano_setorial_valida_geral();

DO $$
DECLARE
    papel text;
BEGIN
    FOR papel IN SELECT rolname FROM pg_roles WHERE rolname IN ('slt_user', 'sigma_user') LOOP
        EXECUTE format('GRANT SELECT, INSERT, UPDATE ON demandas.plano_setorial TO %I', papel);
    END LOOP;
END $$;

COMMIT;
