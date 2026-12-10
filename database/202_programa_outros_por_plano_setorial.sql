-- 202 — «Outros programas» por plano setorial; plano ativo/inativo.
-- Executar após 201_plano_setorial.sql.
--
-- 1) Cada plano setorial ganha o seu programa sentinela
--    PROG-OUTROS-<plano setorial>, pai dos projetos ligados ao plano setorial
--    sem programa definido. O projeto aponta para ele com vinculo_tipo
--    'programa' (o trigger fn_projeto_hierarquia mantém o programa escolhido).
-- 2) demandas.plano ganha «ativo». PLANO-PEF deixa de ser plano geral: virou
--    o plano setorial PS-FERROVIARIO do PLI. Não tem programas reais nem
--    projetos; fica inativo, sem ser apagado.
-- 3) Os seis programas rodoviários do PLI passam ao Plano Rodoviário Paulista
--    (lista de códigos conferida).
BEGIN;

-- 1) Sentinela por plano setorial -------------------------------------------
DROP INDEX IF EXISTS demandas.ux_programa_sentinela_por_plano;
CREATE UNIQUE INDEX IF NOT EXISTS ux_programa_sentinela_por_plano
    ON demandas.programa (plano_id, COALESCE(plano_setorial_codigo, ''))
    WHERE sentinela;

-- O sentinela do plano geral é o que não tem plano setorial.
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
     WHERE plano_id = p_plano_id AND sentinela AND plano_setorial_codigo IS NULL;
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
    r.plano_setorial_codigo := NULL;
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

CREATE OR REPLACE FUNCTION demandas.fn_programa_outros_do_plano_setorial(p_codigo varchar)
RETURNS UUID
LANGUAGE plpgsql
AS $$
DECLARE
    v_id UUID;
    v_ps RECORD;
    r    demandas.programa%ROWTYPE;
BEGIN
    SELECT id INTO v_id FROM demandas.programa WHERE sentinela AND plano_setorial_codigo = p_codigo;
    IF FOUND THEN
        RETURN v_id;
    END IF;

    SELECT ps.codigo, ps.nome, pl.id AS plano_id INTO v_ps
      FROM demandas.plano_setorial ps
      JOIN demandas.plano pl ON pl.codigo = ps.plano_geral_codigo
     WHERE ps.codigo = p_codigo;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Plano setorial % não encontrado', p_codigo;
    END IF;

    SELECT * INTO r FROM demandas.programa WHERE codigo = 'PROG-OUTROS';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Programa modelo PROG-OUTROS não encontrado';
    END IF;

    r.id := uuid_generate_v4();
    r.codigo := 'PROG-OUTROS-' || v_ps.codigo;
    r.plano_id := v_ps.plano_id;
    r.plano_setorial_codigo := v_ps.codigo;
    r.nome := left('Outros programas — ' || v_ps.nome, 200);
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
     WHERE pu.plano_id = v_ps.plano_id
    ON CONFLICT DO NOTHING;

    RETURN r.id;
END;
$$;

-- Validação do programa: sentinela só tem plano setorial se for o dele.
CREATE OR REPLACE FUNCTION demandas.fn_programa_valida_plano_setorial()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_geral varchar;
    v_plano varchar;
BEGIN
    IF NEW.plano_setorial_codigo IS NULL THEN
        RETURN NEW;
    END IF;
    IF NEW.sentinela AND NEW.codigo IS DISTINCT FROM 'PROG-OUTROS-' || NEW.plano_setorial_codigo THEN
        RAISE EXCEPTION 'Programa sentinela % não pertence ao plano setorial %.',
            NEW.codigo, NEW.plano_setorial_codigo USING ERRCODE = 'check_violation';
    END IF;
    SELECT plano_geral_codigo INTO v_geral FROM demandas.plano_setorial WHERE codigo = NEW.plano_setorial_codigo;
    SELECT codigo INTO v_plano FROM demandas.plano WHERE id = NEW.plano_id;
    IF v_geral IS DISTINCT FROM v_plano THEN
        RAISE EXCEPTION 'Plano setorial % pertence ao plano geral %, e o programa % ao plano %.',
            NEW.plano_setorial_codigo, v_geral, NEW.codigo, v_plano USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

-- Todo plano setorial novo ganha o seu sentinela.
CREATE OR REPLACE FUNCTION demandas.fn_plano_setorial_cria_programa_outros()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM demandas.fn_programa_outros_do_plano_setorial(NEW.codigo);
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_plano_setorial_cria_programa_outros ON demandas.plano_setorial;
CREATE TRIGGER trg_plano_setorial_cria_programa_outros
    AFTER INSERT ON demandas.plano_setorial
    FOR EACH ROW EXECUTE FUNCTION demandas.fn_plano_setorial_cria_programa_outros();

SELECT demandas.fn_programa_outros_do_plano_setorial(codigo) FROM demandas.plano_setorial;

-- 2) Plano ativo/inativo -----------------------------------------------------
ALTER TABLE demandas.plano ADD COLUMN IF NOT EXISTS ativo boolean NOT NULL DEFAULT true;
COMMENT ON COLUMN demandas.plano.ativo IS
    'Plano inativo sai da árvore dos painéis e das listas de escolha; o registro é mantido.';

UPDATE demandas.plano SET ativo = false WHERE codigo = 'PLANO-PEF';

-- 3) Programas rodoviários do PLI no Plano Rodoviário Paulista ---------------
UPDATE demandas.programa
   SET plano_setorial_codigo = 'PS-RODOVIARIO'
 WHERE codigo IN ('I-PRO-67656B22', 'I-PRO-0EFA48D8', 'I-PRO-669B8106',
                  'I-PRO-1FB65A80', 'I-PRO-FFDCD7C5', 'I-PRO-CA164DE2')
   AND NOT sentinela;

COMMIT;
