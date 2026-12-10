-- 204 — Plano setorial é um plano: abrangência e plano geral em demandas.plano.
-- Executar após 202_programa_outros_por_plano_setorial.sql.
--
-- Substitui o domínio demandas.plano_setorial (201/202). A única distinção de
-- nível entre planos é a abrangência:
--   multisetorial — plano geral (ex.: PLI-SP 2050);
--   setorial      — plano setorial, ligado a um plano geral (plano_geral_id).
-- O programa volta a apontar só para o seu plano (geral ou setorial). Cada
-- plano, inclusive o setorial, tem o seu «Outros programas» (migração 198).
--
-- O responsável do plano passa a aceitar várias instituições do SIGMA
-- (demandas.plano_instituicao_responsavel); plano.responsavel guarda os nomes.
--
-- Remoções por lista de códigos conferida (nenhum projeto vinculado):
--   seis programas rodoviários criados por SQL em 10/12/2026 (serão
--   recadastrados pelos endpoints de cadastro) e os sete «Outros programas»
--   de plano setorial da migração 202.
BEGIN;

-- 1) Abrangência e plano geral ------------------------------------------------
ALTER TABLE demandas.plano
    ADD COLUMN IF NOT EXISTS abrangencia varchar(20) NOT NULL DEFAULT 'multisetorial',
    ADD COLUMN IF NOT EXISTS plano_geral_id uuid REFERENCES demandas.plano (id) ON DELETE RESTRICT;

ALTER TABLE demandas.plano DROP CONSTRAINT IF EXISTS ck_plano_abrangencia;
ALTER TABLE demandas.plano ADD CONSTRAINT ck_plano_abrangencia
    CHECK (abrangencia IN ('multisetorial', 'setorial'));
ALTER TABLE demandas.plano DROP CONSTRAINT IF EXISTS ck_plano_geral_do_setorial;
ALTER TABLE demandas.plano ADD CONSTRAINT ck_plano_geral_do_setorial
    CHECK ((abrangencia = 'setorial') = (plano_geral_id IS NOT NULL) AND plano_geral_id IS DISTINCT FROM id);

COMMENT ON COLUMN demandas.plano.abrangencia IS
    'multisetorial (plano geral) ou setorial (plano setorial, ligado a um plano geral).';
COMMENT ON COLUMN demandas.plano.plano_geral_id IS
    'Plano geral (multisetorial) do plano setorial; nulo nos planos gerais.';

CREATE INDEX IF NOT EXISTS idx_plano_plano_geral ON demandas.plano (plano_geral_id);

-- O plano geral é multisetorial; plano geral com setoriais não vira setorial.
CREATE OR REPLACE FUNCTION demandas.fn_plano_valida_abrangencia()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.plano_geral_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM demandas.plano WHERE id = NEW.plano_geral_id AND abrangencia = 'multisetorial'
    ) THEN
        RAISE EXCEPTION 'O plano geral de % precisa ter abrangência multisetorial.', NEW.codigo
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.abrangencia = 'setorial' AND TG_OP = 'UPDATE' AND EXISTS (
        SELECT 1 FROM demandas.plano WHERE plano_geral_id = NEW.id
    ) THEN
        RAISE EXCEPTION 'O plano % tem planos setoriais vinculados e não pode ser setorial.', NEW.codigo
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_plano_valida_abrangencia ON demandas.plano;
CREATE TRIGGER trg_plano_valida_abrangencia
    BEFORE INSERT OR UPDATE OF abrangencia, plano_geral_id ON demandas.plano
    FOR EACH ROW EXECUTE FUNCTION demandas.fn_plano_valida_abrangencia();

-- 2) Responsáveis (várias instituições) ---------------------------------------
CREATE TABLE IF NOT EXISTS demandas.plano_instituicao_responsavel (
    plano_id              uuid NOT NULL REFERENCES demandas.plano (id) ON DELETE CASCADE,
    sigma_instituicao_id  uuid NOT NULL,
    instituicao_nome      text NOT NULL DEFAULT '',
    instituicao_cnpj      varchar(20) NOT NULL DEFAULT '',
    ordem                 integer NOT NULL DEFAULT 0,
    PRIMARY KEY (plano_id, sigma_instituicao_id)
);
COMMENT ON TABLE demandas.plano_instituicao_responsavel IS
    'Instituições (SIGMA) responsáveis pela execução do plano.';

DO $$
DECLARE
    papel text;
BEGIN
    FOR papel IN SELECT rolname FROM pg_roles WHERE rolname IN ('slt_user', 'sigma_user') LOOP
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON demandas.plano_instituicao_responsavel TO %I', papel);
    END LOOP;
END $$;

-- 3) PEF-SP é o plano setorial ferroviário do PLI ------------------------------
UPDATE demandas.plano
   SET abrangencia = 'setorial',
       plano_geral_id = (SELECT id FROM demandas.plano WHERE codigo = 'PLANO-PLI'),
       ativo = true
 WHERE codigo = 'PLANO-PEF';

-- 4) Remove o domínio plano_setorial (201/202) --------------------------------
DELETE FROM demandas.programa_unidade_espacial
 WHERE programa_id IN (SELECT id FROM demandas.programa WHERE codigo IN (
    'I-PRO-C5B1D7DD', 'I-PRO-125FD1FC', 'I-PRO-800D2ABF', 'I-PRO-4371A218', 'I-PRO-97F77743', 'I-PRO-F528AAA8',
    'PROG-OUTROS-PS-RODOVIARIO', 'PROG-OUTROS-PS-FERROVIARIO', 'PROG-OUTROS-PS-SHORTLINES',
    'PROG-OUTROS-PS-DUTOVIARIO', 'PROG-OUTROS-PS-PORTUARIO', 'PROG-OUTROS-PS-HIDROVIARIO',
    'PROG-OUTROS-PS-APOIO-CARGA'));
DELETE FROM demandas.indicadores
 WHERE programa_id IN (SELECT id FROM demandas.programa WHERE codigo IN (
    'I-PRO-C5B1D7DD', 'I-PRO-125FD1FC', 'I-PRO-800D2ABF', 'I-PRO-4371A218', 'I-PRO-97F77743', 'I-PRO-F528AAA8'));
DELETE FROM demandas.programa WHERE codigo IN (
    'I-PRO-C5B1D7DD', 'I-PRO-125FD1FC', 'I-PRO-800D2ABF', 'I-PRO-4371A218', 'I-PRO-97F77743', 'I-PRO-F528AAA8',
    'PROG-OUTROS-PS-RODOVIARIO', 'PROG-OUTROS-PS-FERROVIARIO', 'PROG-OUTROS-PS-SHORTLINES',
    'PROG-OUTROS-PS-DUTOVIARIO', 'PROG-OUTROS-PS-PORTUARIO', 'PROG-OUTROS-PS-HIDROVIARIO',
    'PROG-OUTROS-PS-APOIO-CARGA');

DROP TRIGGER IF EXISTS trg_programa_valida_plano_setorial ON demandas.programa;
DROP FUNCTION IF EXISTS demandas.fn_programa_valida_plano_setorial();
DROP TRIGGER IF EXISTS trg_plano_setorial_cria_programa_outros ON demandas.plano_setorial;
DROP FUNCTION IF EXISTS demandas.fn_plano_setorial_cria_programa_outros();
DROP FUNCTION IF EXISTS demandas.fn_programa_outros_do_plano_setorial(varchar);
DROP TRIGGER IF EXISTS trg_plano_setorial_valida_geral ON demandas.plano_setorial;
DROP FUNCTION IF EXISTS demandas.fn_plano_setorial_valida_geral();

DROP INDEX IF EXISTS demandas.ux_programa_sentinela_por_plano;
DROP INDEX IF EXISTS demandas.idx_programa_plano_setorial;
ALTER TABLE demandas.programa DROP COLUMN IF EXISTS plano_setorial_codigo;
CREATE UNIQUE INDEX ux_programa_sentinela_por_plano ON demandas.programa (plano_id) WHERE sentinela;

DROP TABLE IF EXISTS demandas.plano_setorial;

-- Sentinela do plano: volta à forma da 198 (sem a coluna removida).
CREATE OR REPLACE FUNCTION demandas.fn_programa_outros_do_plano(p_plano_id UUID)
RETURNS UUID
LANGUAGE plpgsql
AS $$
DECLARE
    v_id    UUID;
    v_plano RECORD;
    r       demandas.programa%ROWTYPE;
BEGIN
    SELECT id INTO v_id
      FROM demandas.programa
     WHERE plano_id = p_plano_id AND sentinela;
    IF FOUND THEN
        RETURN v_id;
    END IF;

    SELECT id, codigo, nome INTO v_plano FROM demandas.plano WHERE id = p_plano_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Plano % não encontrado', p_plano_id;
    END IF;

    SELECT * INTO r FROM demandas.programa WHERE codigo = 'PROG-OUTROS';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Programa modelo PROG-OUTROS não encontrado';
    END IF;

    r.id := uuid_generate_v4();
    r.codigo := 'PROG-OUTROS-' || CASE
        WHEN length(v_plano.codigo) <= 52 THEN v_plano.codigo
        ELSE substr(md5(v_plano.codigo), 1, 16)
    END;
    r.plano_id := p_plano_id;
    r.nome := left('Outros programas — ' || v_plano.nome, 200);
    r.sentinela := TRUE;
    r.geometria := NULL;
    r.geometria_origem := NULL;
    r.criado_em := CURRENT_TIMESTAMP;
    r.atualizado_em := CURRENT_TIMESTAMP;
    r.status_atualizado_em := CURRENT_TIMESTAMP;

    INSERT INTO demandas.programa SELECT (r).*;

    INSERT INTO demandas.programa_unidade_espacial (programa_id, unidade_espacial_id)
    SELECT r.id, pu.unidade_espacial_id
      FROM demandas.plano_unidade_espacial pu
     WHERE pu.plano_id = p_plano_id
    ON CONFLICT DO NOTHING;

    RETURN r.id;
END;
$$;

COMMIT;
