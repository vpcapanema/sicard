-- SICARD — Um programa «Outros programas» por plano.
-- Executar após 197_codigo_tipo_analise_ahp.sql.
--
-- Antes havia um único PROG-OUTROS, filho de PLANO-OUTROS. Um projeto ligado
-- direto a um plano real caía nele e, na árvore, subia para «Outros planos».
-- Agora cada plano tem o seu programa sentinela; o projeto sem programa fica
-- sempre dentro do plano ao qual foi ligado. PROG-OUTROS continua sendo o
-- sentinela de PLANO-OUTROS.
--
-- Esta migração NÃO move projetos existentes. A correção dos projetos já
-- gravados é feita à parte, sobre lista de ids conferida.

BEGIN;

-- 1) Marca de sentinela -------------------------------------------------------
ALTER TABLE demandas.programa
    ADD COLUMN IF NOT EXISTS sentinela BOOLEAN NOT NULL DEFAULT FALSE;

COMMENT ON COLUMN demandas.programa.sentinela IS
    'Programa «Outros programas» do sistema: pai de projetos ligados ao plano sem programa';

UPDATE demandas.programa SET sentinela = TRUE WHERE codigo = 'PROG-OUTROS';

CREATE UNIQUE INDEX IF NOT EXISTS ux_programa_sentinela_por_plano
    ON demandas.programa (plano_id) WHERE sentinela;

-- 2) Garante o sentinela de um plano (cria a partir do modelo PROG-OUTROS) ---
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

-- 3) Todo plano novo ganha o seu sentinela -----------------------------------
CREATE OR REPLACE FUNCTION demandas.fn_plano_cria_programa_outros()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM demandas.fn_programa_outros_do_plano(NEW.id);
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_plano_cria_programa_outros ON demandas.plano;
CREATE TRIGGER trg_plano_cria_programa_outros
    AFTER INSERT ON demandas.plano
    FOR EACH ROW EXECUTE FUNCTION demandas.fn_plano_cria_programa_outros();

-- Planos existentes.
SELECT demandas.fn_programa_outros_do_plano(id) FROM demandas.plano;

-- 4) Projeto: sem vínculo a programa → sentinela do seu plano; cadeia coerente
CREATE OR REPLACE FUNCTION demandas.fn_projeto_hierarquia()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_plano_id     UUID;
    v_plano_codigo TEXT;
BEGIN
    IF NOT (NEW.vinculo_institucional AND NEW.vinculo_tipo = 'programa') THEN
        SELECT id INTO v_plano_id FROM demandas.plano WHERE codigo = NEW.plano_id;
        IF FOUND THEN
            NEW.programa_id := demandas.fn_programa_outros_do_plano(v_plano_id);
        END IF;
    END IF;

    SELECT pl.codigo INTO v_plano_codigo
      FROM demandas.programa pg
      JOIN demandas.plano pl ON pl.id = pg.plano_id
     WHERE pg.id = NEW.programa_id;

    IF v_plano_codigo IS DISTINCT FROM NEW.plano_id THEN
        RAISE EXCEPTION 'Projeto %: plano % diferente do plano % do programa',
            NEW.codigo, NEW.plano_id, v_plano_codigo;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_projeto_hierarquia ON demandas.projeto;
CREATE TRIGGER trg_projeto_hierarquia
    BEFORE INSERT OR UPDATE OF plano_id, programa_id, vinculo_institucional, vinculo_tipo
    ON demandas.projeto
    FOR EACH ROW EXECUTE FUNCTION demandas.fn_projeto_hierarquia();

-- 5) Programa que muda de plano leva seus projetos junto --------------------
CREATE OR REPLACE FUNCTION demandas.fn_programa_propaga_plano()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.sentinela THEN
        RAISE EXCEPTION 'O programa sentinela % não pode mudar de plano', NEW.codigo;
    END IF;
    UPDATE demandas.projeto
       SET plano_id = (SELECT codigo FROM demandas.plano WHERE id = NEW.plano_id)
     WHERE programa_id = NEW.id;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_programa_propaga_plano ON demandas.programa;
CREATE TRIGGER trg_programa_propaga_plano
    AFTER UPDATE OF plano_id ON demandas.programa
    FOR EACH ROW WHEN (OLD.plano_id IS DISTINCT FROM NEW.plano_id)
    EXECUTE FUNCTION demandas.fn_programa_propaga_plano();

-- 6) Plano que muda de código atualiza o código guardado no projeto ---------
CREATE OR REPLACE FUNCTION demandas.fn_plano_propaga_codigo()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE demandas.projeto SET plano_id = NEW.codigo WHERE plano_id = OLD.codigo;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_plano_propaga_codigo ON demandas.plano;
CREATE TRIGGER trg_plano_propaga_codigo
    AFTER UPDATE OF codigo ON demandas.plano
    FOR EACH ROW WHEN (OLD.codigo IS DISTINCT FROM NEW.codigo)
    EXECUTE FUNCTION demandas.fn_plano_propaga_codigo();

COMMIT;
