"""Agregação de routers da API."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from api.deps.access_policy import require_module_policy

from api.routers.auth import router as auth_router
from api.routers.admin_tabelas import router as admin_tabelas_router
from api.routers.agrupamentos_demandas import router as agrupamentos_demandas_router
from api.routers.analise_demanda import router as analise_demanda_router
from api.routers.atributos_objetos import router as atributos_objetos_router
from api.routers.comparacao_colaborativa import router as comparacao_colaborativa_router
from api.routers.complementacao import router as complementacao_router
from api.routers.configuracoes import router as configuracoes_router
from api.routers.demandas import router as demandas_router
from api.routers.dominios import router as dominios_router
from api.routers.email import router as email_router
from api.routers.encaminhamentos import router as encaminhamentos_router
from api.routers.email_convites import router as email_convites_router
from api.routers.lembretes_ahp import router as lembretes_ahp_router
from api.routers.geo import router as geo_router
from api.routers.geoespacial import router as geoespacial_router
from api.routers.geometria import router as geometria_router
from api.routers.health import router as health_router
from api.routers.hierarquizacoes import router as hierarquizacoes_router
from api.routers.objetos_ahp import router as objetos_ahp_router
from api.routers.painel import router as painel_router
from api.routers.planos import router as planos_router
from api.routers.programas import router as programas_router
from api.routers.sei_documentos import router as sei_documentos_router
from api.routers.sigma import router as sigma_router
from api.routers.universo import router as universo_router
from api.routers.superficie_criterios import router as superficie_criterios_router
from api.routers.pesquisa_experiencia import router as pesquisa_experiencia_router

api_router = APIRouter(prefix="/api", dependencies=[Depends(require_module_policy)])
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(email_router)
api_router.include_router(encaminhamentos_router)
api_router.include_router(email_convites_router)
api_router.include_router(lembretes_ahp_router)
api_router.include_router(admin_tabelas_router)
api_router.include_router(agrupamentos_demandas_router)
api_router.include_router(sigma_router)
api_router.include_router(geometria_router)
api_router.include_router(geo_router)
api_router.include_router(geoespacial_router)
api_router.include_router(dominios_router)
api_router.include_router(demandas_router)
api_router.include_router(analise_demanda_router)
api_router.include_router(painel_router)
api_router.include_router(planos_router)
api_router.include_router(programas_router)
api_router.include_router(objetos_ahp_router)
api_router.include_router(configuracoes_router)
api_router.include_router(comparacao_colaborativa_router)
api_router.include_router(complementacao_router)
api_router.include_router(hierarquizacoes_router)
api_router.include_router(atributos_objetos_router)
api_router.include_router(universo_router)
api_router.include_router(sei_documentos_router)
api_router.include_router(superficie_criterios_router)
api_router.include_router(pesquisa_experiencia_router)
