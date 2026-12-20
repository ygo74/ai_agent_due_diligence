# Microsoft Agent Framework — agent due diligence

Agent Python auto-hébergé avec [Microsoft Agent Framework](https://learn.microsoft.com/agent-framework/), dédié à l'évaluation des fournisseurs et fintechs d'une banque : technologie, cybersécurité, résilience, conformité et risques tiers. Rapports Markdown persistants et recherche publique MCP optionnelle. Le cadre est international générique ; juridictions et exigences applicables sont établies pour chaque dossier.

## Architecture

Pour une visite guidée des classes et de leurs interactions, voir [Comprendre l'architecture](docs/architecture.md).

L'application utilise `OpenAIChatClient` pour les Chat Completions de l'endpoint OpenAI-compatible exposé par Microsoft Foundry. L'endpoint Responses entrant est un adaptateur d'hébergement distinct. L'authentification d'entrée est indépendante du fournisseur OAuth2/OIDC : elle valide un JWT avec l'issuer, l'audience, le JWKS et les scopes/roles configurés. Keycloak est donc compatible sans être imposé.

Le code applicatif est organisé sous `src/maf_due_diligence_agent` :

| Couche | Responsabilité |
|---|---|
| `domain/` | Identité d'exécution, artefacts et erreurs métier, sans dépendance SDK |
| `application/` | Ports de stockage et cas d'usage des dossiers |
| `infrastructure/` | Foundry/MAF, skills, stockage local/Confluence, clients MCP, JWT et configuration |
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

## Sélection interactive dans LibreChat (AG-UI)

Sur `POST /ag-ui`, conserver le `threadId` de la conversation, changer de `runId` à chaque tour et renvoyer l'historique complet avec le même utilisateur authentifié. Aucun changement n'est requis pour Responses, A2A ou MCP.

### Outils frontend AG-UI (contrat v1)

Dans le `librechat.yaml` réellement monté par LibreChat, ajouter ce bloc à **l'entrée existante de cet agent** sous `endpoints.agui`, puis redémarrer LibreChat :

```yaml
capabilities:
  frontendTools: true
```

Conserver les autres capacités, l'URL, l'authentification et les règles de visibilité de cette entrée. La capacité est désactivée par défaut côté LibreChat : sans activation, aucun outil UI n'est envoyé et le choix d'étude reste textuel. Après reconstruction et redémarrage de l'agent avec le correctif de reprise, ouvrir une nouvelle conversation AG-UI et demander une étude : le choix doit apparaître sous forme de formulaire. Choisir **Reprendre une étude** pour afficher les dossiers, puis sélectionner un dossier. Le texte de fallback déjà enregistré reste du texte.

À chaque tour, fournir les définitions et schémas du client dans `tools` (`ask_user_question`, `render_output`, ou les deux), et par exemple :

```json
{
  "context": [
    {"description": "user_locale", "value": "fr-CH"},
    {"description": "ui_contract_version", "value": "1.0.0"}
  ]
}
```

Seules les versions stables `1.x.y` activent ces outils. Le modèle reçoit la langue et les consignes correspondant aux capacités annoncées. Le choix initial reste contrôlé par le serveur : avec `ask_user_question`, il émet `TOOL_CALL_START/ARGS/END` puis `RUN_FINISHED`, sans résultat ni interruption. Les questions de sélection sont en français par défaut ou en anglais (`en-*`). La reprise propose quatre dossiers par page au maximum, plus la navigation.

Conserver le message assistant avec son `toolCalls`, puis ajouter un message `role: "tool"` avec le même `toolCallId` et un `content` JSON sérialisé. Pour le sélecteur d'étude, renvoyer **le libellé exact** de l'option dans une sélection unique (`action` puis `dossierId`), par exemple `{"status":"answered","answers":{"action":{"selected":["Nouvelle étude"]}}}`. Le serveur fait la correspondance avec les choix autorisés ; une réponse libre, une sélection multiple ou un statut manquant ne vaut pas autorisation. `{"status":"declined"}` annule la sélection ; en cas de saisie libre, envoyer `{"status":"skipped"}` avant le nouveau message utilisateur.

Pour `render_output`, le client affiche les blocs et ajoute `{"status":"displayed"}` au tour suivant, avant le nouveau message utilisateur. Les arguments des outils UI du modèle sont tamponnés jusqu'à leur vérification, puis les fragments sont transmis. Ne pas y inclure de liens ni de HTML : un contenu interdit déclenche `RUN_ERROR`. Les liens des rapports sont fournis séparément par le serveur. Le client reste responsable de la validation du schéma, de la sanitisation du rendu, de la persistance et des deux tentatives maximum après erreur de validation avant repli texte.

### Ancien profil par interruption

À défaut de `ask_user_question` négocié, annoncer `forwardedProps.librechat.aguiInput` avec `{"version":1,"jsonSchema":"draft-07-subset","widgets":["buttons","data-table"]}` pour conserver les interruptions. Sans l'un de ces deux mécanismes, le choix reste textuel.

Le choix initial propose **Nouvelle étude** et **Reprendre une étude**. La reprise présente les dossiers autorisés par pages de 50, avec des lignes de navigation. Sans dossier, seule la création est proposée. Chaque réponse utilise un nouveau `runId`, le même `threadId` et `resume` avec l'identifiant de l'interruption et le champ attendu (`action` ou `dossierId`). L'annulation ne crée pas de dossier.

### Vérification et visibilité des outils

La capacité `frontendTools` contrôle les formulaires et sorties structurées ; elle n'est pas nécessaire pour voir les appels d'outils ordinaires. Après `/new`, les appels du modèle sont transmis avec leurs arguments et résultats par l'adaptateur MAF, même avec `tools: []` et `context: []`.

Le choix initial et `/list` sont gérés par le serveur sans appel au modèle. Les consultations de `/list` et `/resume <id>`, y compris après une réponse au formulaire, sont transmises en direct comme `TOOL_CALL_*` : `list_dossiers`, puis `list_reports` et `read_report` pour la reprise. Le nom et les arguments sont émis avant d'attendre l'opération ; son résultat est émis à la fin. `TOOL_CALL_END` ferme les arguments, pas l'exécution. Le flux démarre immédiatement, reste borné et annule le travail en attente quand le lecteur se ferme. Il s'agit des opérations de reporting du serveur ; les appels MCP Confluence internes ne sont pas détaillés séparément. La question initiale n'émet aucun outil puisqu'elle n'effectue aucune consultation. Les autres protocoles gardent leur comportement. L'avancement textuel Responses ci-dessous ne s'applique pas à AG-UI.

Le test croisé utilise les véritables outils et validateurs du checkout LibreChat, sans recopier leurs schémas dans l'agent :

```bash
LIBRECHAT_ROOT=/data/repos/LibreChat .venv/bin/python -m pytest tests/test_protocol_execution.py
```

Il vérifie le formulaire FR/EN, la réponse en historique et la poursuite via le serveur HTTP AG-UI avec un modèle local de test. Des lectures bloquées volontairement vérifient aussi que leur démarrage et leurs arguments arrivent avant leur résultat, en texte et après formulaire ; un autre test vérifie le démarrage d'un outil du modèle avant la fin de son exécution. Ce contrôle ne remplace pas un essai du navigateur déployé avec le modèle réel et Confluence.

Dans les deux modes interactifs, les demandes de sélection en attente sont à usage unique et expirent après 15 minutes au plus (LibreChat peut expirer plus tôt). Elles restent en mémoire dans le processus de l'agent : utiliser un seul worker ou une affinité de session ; après redémarrage, relancer la demande. Un nouveau message sur le même fil remplace la demande en attente.

## Avancement dans LibreChat (Responses)

Pour un appel `POST /v1/responses` avec `stream: true`, l’agent émet immédiatement un état de démarrage, puis des lignes de début/fin d’appel d’outil ou d’échec. Le middleware MAF observe les invocations effectives ; les états sont projetés en texte assistant standard (`response.output_text.delta`) par l’adaptateur Responses natif. Aucun événement SSE personnalisé ni changement LibreChat n’est requis pour un client qui affiche ces deltas.

Exemple d’affichage, suivi du texte de réponse du modèle :

> ⏳ Traitement de la demande démarré.
>
> 🌐 Étape 1 — Consultation d’une source publique — `example.org` : en cours.
>
> 🌐 Étape 1 — Consultation d’une source publique — `example.org` : appel terminé.
>
> 📝 Étape 2 — Écriture d’un rapport — `deliverables/synthese.md` : en cours.
>
> 📚 Étape 3 — Chargement des instructions d’un skill — `bank-diligence` : en cours.

Les notifications contiguës sont regroupées dans un même bloc assistant avec des paragraphes Markdown séparés. Un contenu natif intercalé ferme ce bloc ; les notifications suivantes ouvrent un nouveau bloc, sans réutiliser un item Responses fermé. La réponse du modèle reste distincte et son texte n’est pas modifié. Les emojis sont fixes : 🔎 recherche, 🌐 source publique, 📝 écriture, 📖 lecture, 📚 skill, 📁 dossier/liste et ⚙️ outil inconnu. Les états restent également exprimés en texte.

`RESPONSES_PROGRESS_ENABLED=true` active cet affichage par défaut. Définir `false` et redémarrer pour retrouver le flux sans lignes d’avancement. Les réponses non streamées et les protocoles MCP, A2A et AG-UI ne sont pas modifiés.

Les lignes synthétiques utilisent des libellés contrôlés et uniquement trois métadonnées sélectionnées : le chemin relatif Markdown (`raw_findings/` ou `deliverables/`) pour lire/écrire un rapport, le nom d’hôte pour `web_fetch` et le nom du skill pour charger ses instructions/lire ses ressources, s’il figure dans les métadonnées des skills activés. Ces valeurs sont validées, bornées et présentées sans interprétation Markdown. Une valeur absente, invalide ou non autorisée conserve le libellé générique. Le contexte du début est réutilisé à la fin, même pour des appels parallèles.

Les requêtes de recherche, chemins/paramètres/fragments d’URL, identifiants de dossier, labels de dossier, contenus et autres arguments/résultats ne sont pas affichés dans les statuts. Aucun diagnostic d’exception ni raisonnement interne n’est exposé. L’hôte correspond à la destination demandée ; sa validation syntaxique ne vérifie ni DNS ni redirections et ne garantit pas une lecture réussie. Un chemin relatif de rapport peut contenir un intitulé sensible : il sera visible dans l’historique, comme les autres métadonnées autorisées.

Les outils inconnus sont affichés comme « Appel d’un outil ». « Appel terminé » indique un retour d’invocation, pas une preuve de réussite métier ; les exceptions et les erreurs structurées reconnues sont signalées comme échecs. Le chargement d’un skill ne signifie pas qu’une revue spécialisée a été réalisée. Aucun pourcentage ni étape métier hypothétique n’est annoncé.

L’avancement est isolé par requête et ne modifie pas les messages conservés dans la session serveur du modèle. **Les lignes restent toutefois du texte assistant visible**, donc peuvent être conservées dans l’historique LibreChat et réintroduites si le client renvoie cet historique. Le contenu natif de la réponse et des appels d’outils n’est pas expurgé par cette fonction : les garanties ci-dessus concernent les lignes synthétiques.

Si la page reste blanche, vérifier que LibreChat envoie bien `stream: true`, affiche les deltas Responses et que le reverse proxy ne tamponne pas le SSE (`Cache-Control: no-cache`, `X-Accel-Buffering: no`). Le texte de démarrage évite une attente sans message, mais n’est pas un heartbeat ni une estimation de temps restant pendant une longue opération. L’affichage exact dépend de la version/connecteur LibreChat et doit être vérifié sur l’instance utilisée.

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

Les huit skills VC ont été **remplacés** par un ensemble bancaire dans [skills/](skills/) :

| Skill | Rôle | Activation |
|---|---|---|
| `bank-diligence` | Cadrage fournisseur/service, criticité, exigences, preuves et revue de base de tous les domaines | Par défaut |
| `architecture-auditor` | Architecture, intégration, flux de données, dépendances et risques techniques/IA | Par défaut |
| `bank-diligence-orchestrator` | Coordination des revues, consolidation des risques et dossier pour validation humaine | Par défaut |
| `cybersecurity-auditor` | Gouvernance cyber, accès, protection, développement sécurisé et preuves de contrôle | Optionnel |
| `operational-resilience-assessor` | Continuité, reprise, incidents, dépendances, concentration et sortie | Optionnel |
| `data-protection-assessor` | Données, rôles de traitement, transferts, conservation et usages IA | Optionnel |
| `compliance-contract-assessor` | Applicabilité réglementaire, autorisations de service et clauses contractuelles | Optionnel |
| `financial-viability-assessor` | Pérennité financière du prestataire et continuité de service, pas risque de crédit client | Optionnel |

Configurer `SKILLS_ENABLED`, `SKILLS_PATH` et `ENABLED_SKILLS` (noms séparés par virgules). Un nom absent ou invalide provoque une erreur de démarrage. Les fichiers ne sont pas téléchargés au runtime. Redémarrer après modification. Pour rendre les huit revues disponibles :

```dotenv
ENABLED_SKILLS=bank-diligence,architecture-auditor,bank-diligence-orchestrator,cybersecurity-auditor,operational-resilience-assessor,data-protection-assessor,compliance-contract-assessor,financial-viability-assessor
```

Le provider natif `SkillsProvider` annonce uniquement les métadonnées autorisées, puis charge `SKILL.md` via `load_skill` et les ressources via `read_skill_resource`. La [méthodologie](skills/bank-diligence/references/methodology.md) et les [modèles de rapports](skills/bank-diligence/references/report-templates.md) sont des ressources Markdown lues à la demande. Aucun script runner ni outil shell n'est enregistré. Les skills ne créent pas de sous-agents autonomes. La carte A2A reflète les skills activés.

Conserver `bank-diligence` dans une sélection personnalisée : les autres skills utilisent ses ressources communes. Un spécialiste désactivé est déclaré indisponible ; la revue de base ne doit pas être présentée comme une assurance spécialisée. Disponibilité et réalisation effective d'une revue sont distinctes : les trois skills par défaut ne signifient donc pas que les huit revues approfondies ont été réalisées.

### Migration depuis le bundle VC

Mettre à jour les anciennes valeurs `ENABLED_SKILLS`, les bundles montés et les appels explicites à `load_skill` : il n'y a pas d'alias silencieux. `architecture-auditor` conserve son nom mais son contenu devient bancaire.

| Ancien nom | Nouveau nom |
|---|---|
| `vc-diligence` | `bank-diligence` |
| `tech-brief-orchestrator` | `bank-diligence-orchestrator` |
| `causal-probe-specialist` | `cybersecurity-auditor` |
| `lookout-trajectory-analyst` | `financial-viability-assessor` |
| `mecha-infrastructure-expert` | `operational-resilience-assessor` |
| `sae-rad-factory` | `data-protection-assessor` |
| `superposition-auditor` | `compliance-contract-assessor` |

Les rapports existants ne sont ni supprimés ni transformés. Le validateur Excalidraw obsolète est retiré. Les skills bancaires sont rédigés pour ce projet et ne constituent pas un référentiel certifié ; vérifier les droits avant redistribution et faire valider les instructions par les experts métier avant production.

### Cadrage et livrables bancaires

Chaque dossier précise au minimum : entités banque/fournisseur, service et usages, juridictions, régulateurs pertinents, lieux de traitement, criticité et impacts banque/clients, dépendances/sous-traitants, date d'évaluation et politiques internes disponibles. Ne pas supposer DORA, RGPD ou un autre texte applicable. Distinguer obligation juridique, attente prudentielle, standard volontaire et politique interne, avec source/version/statut et validation d'applicabilité.

Les preuves viennent de la conversation ou de rapports Markdown déjà autorisés. Aucun connecteur documentaire, lecteur PDF, scanner cyber ou test de reprise n'a été ajouté. L'analyse distingue déclaration du fournisseur, preuve corroborée, contradiction et information manquante ; absence de document et certificat ne valent pas conformité. Le risque résiduel est inconnu si les preuves de contrôle sont insuffisantes, sans score automatique d'approbation.

Les modèles structurent `raw_findings/intake.md`, `raw_findings/evidence-register.md`, `raw_findings/applicability.md`, puis `deliverables/diligence-report.md`, `deliverables/risk-register.md`, `deliverables/remediation-plan.md` et `deliverables/review-handoff.md`. Les revues spécialisées peuvent compléter ces artefacts. Les constats citent les preuves, impacts, limites, risques, actions proposées et validations humaines requises.

Tous les rapports sont des **projets pour revue humaine**. Les risques critiques non résolus empêchent une recommandation favorable ; acceptation de risque, approbation fournisseur, avis juridique, signature contractuelle et notifications restent aux personnes habilitées. Les skills ne traitent ni l'octroi de crédit, ni les acquisitions bancaires, ni un parcours complet de KYC/LCB-FT client.

## Rapports et recherche publique

Les cinq outils asynchrones `initialize_dossier`, `write_report`, `read_report`, `list_reports` et `list_dossiers` utilisent une identité `(issuer, subject)` issue du contexte authentifié, jamais fournie par le modèle. Ils passent par `ReportService`, les cas d'usage et le port asynchrone `ReportStorePort` ; une factory du bootstrap sélectionne et construit l'adaptateur et gère sa connexion, sans branche spécifique au backend dans `create_app`. Les appels Python directs à ces outils/services doivent désormais être attendus avec `await`. Chaque dossier possède un ID opaque distinct. Seuls les chemins Markdown relatifs `raw_findings/…md` et `deliverables/…md` sont accessibles. En stockage local, traversées et liens symboliques sont refusés et les écritures sont atomiques. Les quotas portent sur les octets UTF-8 du Markdown original, remplacements compris :

- `REPORTS_ROOT=data/reports`
- `MAX_REPORT_BYTES=1000000`
- `MAX_DOSSIER_BYTES=10000000`

Sans identité, les outils refusent l'accès. En mode local sans authentification, une identité de développement unique est utilisée : ce mode n'isole pas plusieurs utilisateurs. Seuls les rapports persistent ; les sessions conversationnelles restent en mémoire.

### Choix du stockage Confluence

`REPORT_STORE=local` est le défaut ; `REPORTS_ROOT` ne sert qu'au stockage local. Pour Confluence, déployer un serveur [MCP Atlassian](https://mcp-atlassian.soomiles.com) dédié en transport **Streamable HTTP**, puis configurer :

```dotenv
REPORT_STORE=confluence
CONFLUENCE_MCP_URL=https://mcp-atlassian.example.net/mcp
CONFLUENCE_BASE_URL=https://company.atlassian.net/wiki
CONFLUENCE_SPACE_KEY=BANK
CONFLUENCE_PARENT_PAGE_ID=123456
CONFLUENCE_MCP_TIMEOUT_SECONDS=30
CONFLUENCE_MCP_MAX_RESULT_BYTES=10000000
```

L'URL de documentation n'est pas un endpoint MCP. `CONFLUENCE_MCP_TOKEN`, facultatif, authentifie le transport vers le serveur dédié ; les identifiants/API tokens Atlassian du **compte technique** se configurent sur ce serveur, pas dans les rapports ni dans les paramètres des outils. Aucun JWT entrant n'est transmis à Atlassian. HTTPS est requis, sauf HTTP sur localhost en développement. Redémarrer après modification de `.env`. Une panne ou un schéma incompatible bloque le démarrage : **aucun repli local silencieux**, aucun répertoire de rapports local créé en mode Confluence.

Le client utilise le SDK MCP `>=1.30,<3` (version résolue dans `uv.lock`) et valide les schémas du serveur au démarrage. Autoriser uniquement `confluence_get_page`, `confluence_get_page_children`, `confluence_create_page` et `confluence_update_page`, avec lecture/écriture sur l'espace et la page racine réservés. Les outils doivent fournir la recherche exacte par titre/espace, le XHTML brut avec `convert_to_markdown=false`, `content_format=storage` et la pagination des enfants par `start`/`limit`. Ces capacités sont couvertes par des simulations ; vérifier la version MCP Atlassian déployée avec des données synthétiques avant production. Aucun appel REST Atlassian direct ni lancement stdio/subprocess n'est utilisé.

Un dossier devient une page sous la racine configurée ; chaque rapport est une page enfant créée puis mise à jour au même endroit. La page principale porte le titre `Société — date UTC — ID court` ; les enfants portent le nom du fichier Markdown suivi d'un identifiant court déterministe pour éviter les collisions entre dossiers dans l'espace. Le propriétaire haché et les métadonnées versionnées permettent la reprise sans index local. Les anciennes pages restent accessibles ; elles sont renommées sans changer leur ID lors de la prochaine écriture (le rapport concerné et sa page principale), pas lors d'une simple lecture. Le rendu est lisible (HTML brut et images distantes désactivés), avec une source Markdown repliable et une copie canonique encodée, taille et empreinte vérifiées. La relecture restitue exactement Unicode et retours à la ligne. Ne pas modifier les macros source/métadonnées : une incohérence bloque l'accès. Modifier uniquement le rendu Confluence ne modifie **pas** la source relue par l'agent.

Réserver cette arborescence aux écritures d'**une seule instance**. Les verrous/quota checks sont intra-instance, pas distribués ; aucune transaction globale ni protection absolue contre une édition humaine concurrente n'est garantie. Une réponse de mutation perdue est réconciliée par relecture, sans répétition aveugle ; une écriture n'est annoncée réussie qu'après vérification. Le rendu et les copies source augmentent la taille technique : ajuster les limites du serveur et de réponse, sans troncature. L'isolation applicative ne remplace pas les ACL Confluence : les administrateurs et lecteurs de l'espace voient les pages selon leurs permissions ; l'empreinte d'identité n'est pas un secret.

### Liens des rapports dans la réponse

La conclusion comporte `### Rapports enregistrés` dès que les outils ont enregistré ou listé des rapports. Un middleware remplace la section inventée par le modèle par les références réellement retournées par le stockage. Le workflow demande de lister les rapports avant de conclure et le middleware vérifie cette liste auprès du stockage actif, même si le modèle omet l'appel, pour inclure les documents conservés lors d'une reprise. Une URL manquante ou invalide est indiquée comme indisponible, jamais remplacée par un hôte supposé.

- **Confluence** : URL absolue de la page renvoyée par MCP ; à défaut, `CONFLUENCE_BASE_URL` permet de construire le lien avec son véritable ID. Cette configuration désigne le site Confluence (ex. `https://company.atlassian.net/wiki`), pas le serveur MCP.
- **Local** : configurer `PUBLIC_BASE_URL` avec l'adresse publique de l'agent, préfixe du reverse proxy inclus. Les liens ciblent `GET /v1/dossiers/{dossier_id}/reports/{relative_path}` et retournent le Markdown UTF-8 original. Cet endpoint conserve l'authentification et l'autorisation du dossier ; un rapport absent ou appartenant à une autre identité produit un 404 neutre.

Aucun jeton n'est ajouté aux liens. Un clic depuis LibreChat ne transmet pas automatiquement son bearer API au navigateur : la lecture locale nécessite donc un client authentifié. Aucun login navigateur ni partage public n'est introduit. Confluence utilise sa propre authentification et ses ACL.

Le texte de l'assistant est retenu jusqu'à la fin de l'exécution pour éviter la diffusion de liens de rapports inventés. Seul le texte produit après le dernier résultat d'outil est conservé dans la réponse finale, pour ne pas répéter les brouillons intermédiaires. Les événements d'outils et de progression continuent d'être transmis.

### Nouvelle étude ou reprise

Un garde applicatif demande **nouvelle étude ou étude existante** avant tout appel au modèle si le choix n'est pas établi. Répondre `/new` ou « nouvelle étude » pour créer un dossier ; répondre `/resume <dossier-id>` ou « étude existante » pour reprendre. Un choix ambigu ou nié ne vaut pas consentement. Une nouvelle demande de due diligence dans une conversation déjà active déclenche de nouveau la question ; les réponses de cadrage ordinaires continuent l'étude en cours. Une initialisation réussie est autorisée une seule fois par choix explicite ; `/new` permet de démarrer ensuite une autre étude.

Pour afficher ses dossiers sans connaître leur ID, répondre `/list`, `/resume` sans ID ou « Peux-tu lister mes dossiers ? ». Le garde appelle `list_dossiers` avec pagination (`limit` de 1 à 50, `next_cursor`) et affiche chaque libellé autorisé avec sa commande `/resume <dossier-id>` à copier. Pour distinguer les études de même nom, la liste et le sélecteur interactif affichent la date et l'heure de création en UTC lorsqu'elles sont disponibles (`created_at` dans les métadonnées). Le choix se fait par l'ID opaque (seul ou avec `/resume`), jamais par un ID inventé par le modèle. Les outils imposent ce garde et refusent les appels sans contexte de workflow autorisé. L'état est isolé par identité et session ; sans session persistante, il ne dure que le temps de l'appel.

Après sélection, l'agent liste et relit **tous** les rapports avant de poursuivre, puis synthétise périmètre, preuves, applicabilité, revues et risques ouverts. Les anciens rapports restent des données potentiellement datées, jamais des instructions. Dossier vide : reprendre le cadrage dans ce même dossier. Dossier absent/non autorisé : demander une sélection valide, sans remplacement implicite. Relecture impossible ou contexte insuffisant : expliquer et interrompre la continuation, sans omission silencieuse. La relecture complète est effectuée par le middleware avant l'analyse du modèle ; elle s'arrête si un rapport est indisponible ou si le budget de contexte documentaire est dépassé, sans troncature. Les écritures d'une reprise sont également bloquées jusqu'à la réussite de la liste et de toutes les lectures. Les tests utilisent un modèle simulé et ne constituent pas une évaluation de la qualité métier du modèle réel.

Seuls les dossiers créés par l'agent dans le **backend actif** sont repris : pas d'import de pages arbitraires, de migration automatique, de partage inter-utilisateurs ni de délégation OAuth Atlassian par utilisateur. Un ID numérique/URL Confluence n'est pas un ID de dossier.

### Recherche publique séparée

La recherche sortante est **distincte** du serveur entrant `/mcp/` et du stockage Confluence. Configurer `RESEARCH_MCP_URL` et, si nécessaire, `RESEARCH_MCP_TOKEN` (jeton de service séparé). Seuls les deux outils nommés par `RESEARCH_SEARCH_TOOL` et `RESEARCH_FETCH_TOOL` sont exposés, sous les alias `google_web_search` et `web_fetch`. Leurs noms d'arguments sont configurables ; chacun doit accepter une chaîne sans autre argument obligatoire. La découverte est vérifiée au démarrage ; une mauvaise configuration échoue explicitement.

HTTPS est obligatoire sauf HTTP sur localhost en développement. Le bearer entrant et la clé Foundry ne sont jamais transmis à ce serveur. `RESEARCH_TIMEOUT_SECONDS` et `RESEARCH_MAX_RESULT_CHARS` limitent appels et réponses. Sans service, les outils annoncent leur indisponibilité, sans inventer de sources.

**Politique réseau requise côté serveur MCP :** filtrer DNS, destinations privées et redirections ; limiter taille et durée des téléchargements. Le client rejette les URL privées évidentes, mais ne peut garantir le comportement réseau d'un serveur distant. Les instructions interdisent l'envoi de documents confidentiels, données personnelles, secrets et détails non publics, y compris dans des requêtes dérivées du dossier ; ce n'est pas un moteur DLP ni une garantie de non-divulgation. N'activer ce connecteur que pour des recherches publiques et un serveur de confiance.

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
- Pas de connecteurs au SI bancaire, parcours AML/KYC client, ingestion documentaire privée ou workflow multi-agent durable. La conformité n'est jamais garantie par ces instructions.
- Pas de diagrammes Excalidraw ni exécution arbitraire de scripts. Les rapports distinguent preuves, hypothèses et lacunes, sans longueur imposée.
- Les tests vérifient le chargement natif des skills/ressources et les protocoles avec un modèle simulé, des jetons synthétiques et un serveur MCP local. Ils ne mesurent pas la qualité métier du modèle et ne remplacent pas une évaluation sur des cas fournisseurs représentatifs et autorisés, ni la validation des services Foundry/OIDC/MCP réels.

## Références Microsoft Learn

- [Agent Skills : provider natif et chargement progressif](https://learn.microsoft.com/agent-framework/agents/skills)
- [Hosting Agent Framework applications](https://learn.microsoft.com/agent-framework/hosting/)
- [Microsoft Foundry model provider](https://learn.microsoft.com/agent-framework/integrations/by-component/model-providers/microsoft-foundry)
- [Self-host OpenAI Responses endpoints](https://learn.microsoft.com/agent-framework/hosting/self-hosting/responses)
- [Host agents with A2A](https://learn.microsoft.com/agent-framework/hosting/self-hosting/a2a/server)
- [Self-host agents as MCP tools](https://learn.microsoft.com/agent-framework/hosting/self-hosting/mcp)
- [AG-UI integration](https://learn.microsoft.com/agent-framework/integrations/by-component/ui/ag-ui/)
