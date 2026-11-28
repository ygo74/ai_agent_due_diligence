# Microsoft Agent Framework — agent due diligence

Agent Python auto-hébergé avec [Microsoft Agent Framework](https://learn.microsoft.com/agent-framework/), skills VC/startups, rapports Markdown persistants et recherche publique MCP optionnelle. L'adaptation bancaire reste hors périmètre.

## Architecture

L'application utilise `OpenAIChatClient` pour les Chat Completions de l'endpoint OpenAI-compatible exposé par Microsoft Foundry. L'endpoint Responses entrant est un adaptateur d'hébergement distinct. L'authentification d'entrée est indépendante du fournisseur OAuth2/OIDC : elle valide un JWT avec l'issuer, l'audience, le JWKS et les scopes/roles configurés. Keycloak est donc compatible sans être imposé.

Le code applicatif est organisé sous `src/maf_due_diligence_agent` :

| Couche | Responsabilité |
|---|---|
| `domain/` | Identité d'exécution, artefacts et erreurs métier, sans dépendance SDK |
| `application/` | Ports de stockage et cas d'usage des dossiers |
| `infrastructure/` | Foundry/MAF, skills, stockage local, recherche MCP, JWT et configuration |
| `presentation/` | Middleware HTTP et adaptateurs de protocoles |
| `bootstrap/` | Assemblage et cycle de vie ; factory sans création d'application à l'import |

Le domaine ne dépend pas des couches techniques ; les cas d'usage dépendent du domaine et des ports. Les anciens imports `create_app`, `Settings` et `load_instructions` sont conservés par des modules de compatibilité.

Le même objet Agent Framework est exposé par quatre adaptateurs :

| Protocole | Endpoint |
|---|---|
| OpenAI Responses | `POST /v1/responses` |
| MCP Streamable HTTP | `POST /mcp/` |
| A2A JSON-RPC | `POST /a2a/` |
| AG-UI | `POST /ag-ui` |

La carte A2A est publiée sous `/a2a/.well-known/agent-card.json`. Les appels A2A 1.0 utilisent `A2A-Version: 1.0` et les méthodes `SendMessage` / `SendStreamingMessage`. Les endpoints `/` et `/health` sont publics ; tous les autres endpoints sont protégés, y compris la documentation OpenAPI.

Le MCP entrant conserve sa protection contre le DNS rebinding : définir `PUBLIC_BASE_URL` avec le nom public réellement utilisé par les clients/proxy, pour autoriser le Host et l'Origin correspondants. Les appels Responses ne peuvent pas remplacer les instructions serveur via `instructions` ou des messages `system`/`developer`.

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

## Skills natifs MAF

Les huit skills de [vc-diligence-skill](https://github.com/harryl6798/vc-diligence-skill) sont intégrés localement :

- Activés par défaut : `vc-diligence`, `architecture-auditor`, `tech-brief-orchestrator`.
- Optionnels : `causal-probe-specialist`, `lookout-trajectory-analyst`, `mecha-infrastructure-expert`, `sae-rad-factory`, `superposition-auditor`.

Configurer `SKILLS_ENABLED`, `SKILLS_PATH` et `ENABLED_SKILLS` (noms séparés par virgules). Un nom absent ou invalide provoque une erreur de démarrage. Les fichiers ne sont pas téléchargés au runtime. Redémarrer après modification.

Le provider natif `SkillsProvider` annonce uniquement les métadonnées autorisées, puis charge `SKILL.md` via `load_skill` et les ressources via `read_skill_resource`. Il ne concatène pas les huit instructions dans le prompt. Les lectures de ce bundle de confiance sont autorisées sans interaction ; aucun script runner ni outil shell n'est enregistré. Les skills ne créent pas de sous-agents autonomes. La carte A2A reflète les skills activés, sans confondre métadonnées A2A et chargement MAF.

Révision amont : `9978984d26051a1f2fd64f4272a201ba14f80c39`. Aucun fichier de licence n'était présent dans cette révision ; l'utilisateur a déclaré disposer de l'autorisation de réutilisation et redistribution. Cette déclaration ne constitue pas une nouvelle licence. La [provenance et les adaptations de portabilité](skills/PROVENANCE.json) sont conservées dans le bundle [skills/](skills/) : outils Gemini remplacés, chemins locaux remplacés par dossiers, phases Excalidraw signalées indisponibles. Le validateur amont est conservé sans être exécutable par l'agent. Vérifier les droits avant toute redistribution ultérieure.

Pour mettre à jour : choisir une révision, vérifier les droits et métadonnées, reprendre les adaptations documentées, tester la sélection/lecture native et reconstruire ou remonter le bundle en lecture seule. Les cinq spécialistes contiennent des hypothèses spécifiques à une entreprise et à l'IA médicale ; elles doivent être vérifiées. Un spécialiste désactivé est annoncé indisponible.

## Rapports et recherche publique

Les outils `initialize_dossier`, `write_report`, `read_report` et `list_reports` utilisent une identité `(issuer, subject)` issue du contexte authentifié, jamais fournie par le modèle. Chaque dossier possède un ID opaque distinct. Seuls les fichiers Markdown relatifs sont accessibles ; traversées et liens symboliques sont refusés, les écritures sont atomiques et les quotas sont configurables :

- `REPORTS_ROOT=data/reports`
- `MAX_REPORT_BYTES=1000000`
- `MAX_DOSSIER_BYTES=10000000`

Sans identité, les outils refusent l'accès. En mode local sans authentification, une identité de développement unique est utilisée : ce mode n'isole pas plusieurs utilisateurs. Seuls les rapports persistent ; les sessions conversationnelles restent en mémoire.

La recherche sortante est **distincte** du serveur entrant `/mcp/`. Configurer `RESEARCH_MCP_URL` et, si nécessaire, `RESEARCH_MCP_TOKEN` (jeton de service séparé). Seuls les deux outils nommés par `RESEARCH_SEARCH_TOOL` et `RESEARCH_FETCH_TOOL` sont exposés, sous les alias `google_web_search` et `web_fetch`. Leurs noms d'arguments sont configurables ; chacun doit accepter une chaîne sans autre argument obligatoire. La découverte est vérifiée au démarrage ; une mauvaise configuration échoue explicitement.

HTTPS est obligatoire sauf HTTP sur localhost en développement. Le bearer entrant et la clé Foundry ne sont jamais transmis à ce serveur. `RESEARCH_TIMEOUT_SECONDS` et `RESEARCH_MAX_RESULT_CHARS` limitent appels et réponses. Sans service, les outils annoncent leur indisponibilité, sans inventer de sources.

**Politique réseau requise côté serveur MCP :** filtrer DNS, destinations privées et redirections ; limiter taille et durée des téléchargements. Le client rejette les URL privées évidentes, mais ne peut garantir le comportement réseau d'un serveur distant. Les instructions interdisent l'envoi de documents confidentiels, de données personnelles ou de secrets ; ce n'est pas un moteur DLP. N'activer ce connecteur que pour des recherches publiques et un serveur de confiance.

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

Le `Dockerfile` utilise l'UID non-root 10001 et inclut les skills. La commande `HEALTHCHECK` consulte `/health`. `compose.yaml` monte instructions et skills en lecture seule, et un volume nommé `reports` sur `/app/data/reports`. Ce volume persiste après recréation du conteneur ; `docker compose down -v` le supprimerait. Pour un bind mount personnalisé, préparer ses droits d'écriture pour l'UID 10001. Ne pas partager ce volume avec des processus non fiables ; la sécurité des fichiers suppose un répertoire contrôlé par l'application. Les verrous de quota sont locaux au processus : utiliser un seul worker avec ce stockage, pas plusieurs réplicas partageant le même volume. Les répertoires `data/` sont exclus de Git et du contexte de build.

Pour une image destinée à un registre :

```powershell
docker build -t maf-due-diligence-agent:0.1.0 .
```

## Limites actuelles

- L'état des conversations est en mémoire et donc local au processus. Pour plusieurs réplicas ou des sessions durables, remplacer `AgentState` par une implémentation de stockage partagée et adossée à l'identité OAuth2.
- La clé API Foundry appartient au processus et doit être injectée par le gestionnaire de secrets de la plateforme de déploiement.
- Pas de système bancaire, AML/KYC, accès documentaire privé, conformité réglementaire garantie ni workflow multi-agent durable.
- Pas de diagrammes Excalidraw ni exécution arbitraire de scripts. Les rapports distinguent preuves, hypothèses et lacunes, sans garantir 30 pages.
- Les tests locaux utilisent des doubles de modèle et de services. Ils ne remplacent pas la validation d'inférence avec votre Foundry, fournisseur OIDC et serveur MCP réels.

## Références Microsoft Learn

- [Agent Skills : provider natif et chargement progressif](https://learn.microsoft.com/agent-framework/agents/skills)
- [Hosting Agent Framework applications](https://learn.microsoft.com/agent-framework/hosting/)
- [Microsoft Foundry model provider](https://learn.microsoft.com/agent-framework/integrations/by-component/model-providers/microsoft-foundry)
- [Self-host OpenAI Responses endpoints](https://learn.microsoft.com/agent-framework/hosting/self-hosting/responses)
- [Host agents with A2A](https://learn.microsoft.com/agent-framework/hosting/self-hosting/a2a/server)
- [Self-host agents as MCP tools](https://learn.microsoft.com/agent-framework/hosting/self-hosting/mcp)
- [AG-UI integration](https://learn.microsoft.com/agent-framework/integrations/by-component/ui/ag-ui/)
