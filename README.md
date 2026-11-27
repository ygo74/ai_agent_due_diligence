# Microsoft Agent Framework — agent due diligence

Initialisation d'un agent Python auto-hébergé avec [Microsoft Agent Framework](https://learn.microsoft.com/agent-framework/). Cette base n'ajoute volontairement aucune compétence métier de due diligence : elle fournit uniquement le socle d'hébergement, de sécurité et de connexion au modèle.

## Architecture

L'application utilise `OpenAIChatClient` avec l'API Responses de l'endpoint OpenAI-compatible exposé par Microsoft Foundry. L'authentification d'entrée est indépendante du fournisseur OAuth2/OIDC : elle valide un JWT avec l'issuer, l'audience, le JWKS et les scopes/roles configurés. Keycloak est donc compatible sans être imposé.

Le même objet Agent Framework est exposé par quatre adaptateurs :

| Protocole | Endpoint |
|---|---|
| OpenAI Responses | `POST /v1/responses` |
| MCP Streamable HTTP | `POST /mcp/` |
| A2A JSON-RPC | `POST /a2a/` |
| AG-UI | `POST /ag-ui` |

La carte A2A est publiée sous `/a2a/.well-known/agent-card.json`. Les endpoints `/` et `/health` sont publics ; tous les autres endpoints sont protégés, y compris la documentation OpenAPI.

## Configuration

Créer le fichier local de secrets à partir du modèle fourni :

```powershell
Copy-Item .env.example .env
```

Définir au minimum :

- `FOUNDRY_OPENAI_ENDPOINT` : endpoint de ressource Foundry, ou URL se terminant déjà par `/openai/v1` ;
- `FOUNDRY_MODEL` : nom du déploiement de modèle ;
- `FOUNDRY_API_KEY` : clé API du endpoint Foundry ;
- `OAUTH_ISSUER` : issuer OAuth2/OIDC, par exemple `https://keycloak/realms/my-realm` ;
- `OAUTH_AUDIENCE` : audience du jeton ;
- `OAUTH_JWKS_URL` : facultatif si le document de découverte OIDC est accessible ;
- `OAUTH_REQUIRED_SCOPES` et `OAUTH_REQUIRED_ROLES` : politiques séparées par des virgules.

`OAUTH_ROLES_CLAIM` permet d'indiquer un chemin personnalisé comme `roles` ou `authorization.roles`. Les claims `realm_access.roles` et `resource_access.<audience>.roles` de Keycloak sont pris en charge nativement. Ne jamais versionner `.env`.

## Instructions sans modification de code

Au démarrage, les instructions système sont chargées depuis [AGENTS.md](./AGENTS.md), puis depuis [WORKFLOW.md](./WORKFLOW.md). Modifier ces fichiers, ou monter d'autres fichiers en lecture seule dans le container, puis redémarrer l'instance. Leurs emplacements sont configurables avec `AGENTS_FILE` et `WORKFLOW_FILE`.

Le contenu fourni doit rester descriptif : les entrées utilisateur, les documents et les résultats d'outils ne doivent jamais pouvoir remplacer ces instructions.

## Exécution locale

```powershell
uv sync --extra dev --prerelease=allow
uv run --prerelease=allow python -m maf_due_diligence_agent
```

Pour un test local sans fournisseur d'identité uniquement :

```powershell
$env:AUTH_ENABLED="false"
uv run --no-sync python -m maf_due_diligence_agent
```

Ne pas utiliser `AUTH_ENABLED=false` hors d'un environnement local isolé.

## Container

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Le `Dockerfile` utilise un utilisateur non-root. La commande `HEALTHCHECK` consulte `/health`. `compose.yaml` monte les instructions en lecture seule pour permettre leur mise à jour sans reconstruire l'image, avec un redémarrage de l'application.

Pour une image destinée à un registre :

```powershell
docker build -t maf-due-diligence-agent:0.1.0 .
```

## Limites actuelles

- L'état des conversations est en mémoire et donc local au processus. Pour plusieurs réplicas ou des sessions durables, remplacer `AgentState` par une implémentation de stockage partagée et adossée à l'identité OAuth2.
- La clé API Foundry appartient au processus et doit être injectée par le gestionnaire de secrets de la plateforme de déploiement.
- Aucun outil métier, accès documentaire, système bancaire ou effet externe n'est configuré dans cette initialisation.

## Références Microsoft Learn

- [Hosting Agent Framework applications](https://learn.microsoft.com/agent-framework/hosting/)
- [Microsoft Foundry model provider](https://learn.microsoft.com/agent-framework/integrations/by-component/model-providers/microsoft-foundry)
- [Self-host OpenAI Responses endpoints](https://learn.microsoft.com/agent-framework/hosting/self-hosting/responses)
- [Host agents with A2A](https://learn.microsoft.com/agent-framework/hosting/self-hosting/a2a/server)
- [Self-host agents as MCP tools](https://learn.microsoft.com/agent-framework/hosting/self-hosting/mcp)
- [AG-UI integration](https://learn.microsoft.com/agent-framework/integrations/by-component/ui/ag-ui/)
