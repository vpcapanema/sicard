-- SICARD — Reorganização da hierarquia só pelo Gestor; exclusão só pelo Administrador.
-- Executar após 199_projeto_plano_fk.sql.
--
-- mocad.reorganizar_hierarquia: trocar o plano de um programa e o plano/programa
-- de um projeto pela tabela de demandas, com confirmação de senha.
-- mocad.excluir passa do Analista para o Administrador.

BEGIN;

INSERT INTO usuarios.permissao (codigo, nome, descricao, modulo, tipo) VALUES
 ('mocad.reorganizar_hierarquia', 'Reorganizar hierarquia de demandas',
  'Alterar o plano de programas e o plano/programa de projetos, com confirmação de senha.',
  'mocad', 'operacao')
ON CONFLICT (codigo) DO NOTHING;

INSERT INTO usuarios.perfil_permissao (perfil_codigo, permissao_codigo, escopo)
SELECT p.codigo, v.permissao, 'todos'
FROM (VALUES ('GESTOR', 'mocad.reorganizar_hierarquia'),
             ('ADMIN', 'mocad.excluir')) v(sigla, permissao)
JOIN usuarios.perfil p ON p.sigla = v.sigla
ON CONFLICT (perfil_codigo, permissao_codigo) DO NOTHING;

DELETE FROM usuarios.perfil_permissao pp
 USING usuarios.perfil p
 WHERE pp.perfil_codigo = p.codigo
   AND p.sigla = 'ANALISTA'
   AND pp.permissao_codigo = 'mocad.excluir';

COMMIT;
