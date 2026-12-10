-- SICARD — Chave estrangeira de projeto.plano_id para plano.codigo.
-- Executar após 198_programa_outros_por_plano.sql.
--
-- projeto.plano_id guarda o código do plano (não o UUID). Até aqui não havia
-- FK: qualquer texto era aceito. Agora o banco exige um plano existente.
-- ON UPDATE CASCADE substitui o trigger trg_plano_propaga_codigo (198), que
-- fazia o mesmo à mão. ON DELETE RESTRICT: plano com projetos não é excluído.

BEGIN;

DROP TRIGGER IF EXISTS trg_plano_propaga_codigo ON demandas.plano;
DROP FUNCTION IF EXISTS demandas.fn_plano_propaga_codigo();

ALTER TABLE demandas.projeto
    DROP CONSTRAINT IF EXISTS projeto_plano_codigo_fkey;

ALTER TABLE demandas.projeto
    ADD CONSTRAINT projeto_plano_codigo_fkey
    FOREIGN KEY (plano_id) REFERENCES demandas.plano (codigo)
    ON UPDATE CASCADE ON DELETE RESTRICT;

CREATE INDEX IF NOT EXISTS idx_projeto_plano_id ON demandas.projeto (plano_id);

COMMIT;
