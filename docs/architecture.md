# Comprendre l'architecture

Ce guide suit une requête depuis son entrée jusqu'à la sauvegarde des rapports. Les flèches représentent des appels ou des dépendances, pas nécessairement des héritages. Les schémas sont au format Mermaid.

## Vue d'ensemble

```mermaid
flowchart TD
    Client[Client] --> HTTP[FastAPI et adaptateurs de protocoles]
    HTTP --> Agent[Agent Microsoft Agent Framework]
    Agent --> Workflow[StudyWorkflowMiddleware]
    Workflow --> Guard[StudyWorkflowGuard]
    Agent --> Manifest[ReportManifestMiddleware]
    Agent --> Tools[Outils de rapports]
    Tools --> Service[ReportService]
    Manifest --> Service
    Workflow --> Service
    Service --> Cases[Cas d'usage]
    Cases --> Port[ReportStorePort]
    Port -. implémenté par .-> Local[LocalReportStore]
    Port -. implémenté par .-> Confluence[ConfluenceReportStore]
    Local --> Files[Fichiers locaux]
    Confluence --> MCP[AtlassianMCPClient]
    MCP --> Server[Serveur MCP Atlassian]
```

| Élément | Rôle |
| --- | --- |
| `create_app` | Assemble les dépendances, les routes et le cycle de vie de l'application. |
| `Agent` | Orchestre le modèle, les outils, les providers de contexte et les middlewares. |
| `StudyWorkflowMiddleware` | Résout le choix nouvelle étude/reprise avant l'appel au modèle et prépare la relecture d'une reprise. |
| `StudyWorkflowGuard` | Conserve l'état du choix et contrôle les opérations autorisées pour chaque session. |
| `ReportManifestMiddleware` | Reconstitue la section finale des rapports à partir des résultats de stockage vérifiés. |
| `ReportService` | Façade qui délègue les cinq opérations aux cas d'usage correspondants. |
| `ReportStorePort` | Contrat asynchrone utilisé par les cas d'usage, indépendant du stockage concret. |
| `LocalReportStore` / `ConfluenceReportStore` | Implémentations du contrat pour les fichiers locaux ou Confluence. |

## Assemblage au démarrage

La fonction [create_app](../src/maf_due_diligence_agent/bootstrap/application.py) est le point d'assemblage : elle construit le stockage et le service, puis prépare les outils, l'agent et les routes. [create_agent](../src/maf_due_diligence_agent/infrastructure/agent_framework/factory.py) configure le client du modèle, les instructions, les providers et les deux middlewares. La sélection du stockage est isolée dans [create_report_store](../src/maf_due_diligence_agent/bootstrap/report_store.py).

```mermaid
flowchart LR
    Settings[Settings] --> App[create_app]
    App --> StoreFactory[create_report_store]
    StoreFactory --> Store[Stockage configuré]
    App --> Service[ReportService]
    Store --> Service
    App --> AgentFactory[create_agent]
    Service --> Tools[report_tools_for_service]
    Tools --> AgentFactory
    App --> Skills[create_skills_provider si activé]
    Skills --> AgentFactory
    App --> Research[PublicResearchGateway]
    Research --> AgentFactory
    AgentFactory --> Agent[Agent]
    Agent --> Routes[Adaptateurs HTTP et protocoles]
```

Pendant le cycle de vie FastAPI, le serveur d'authentification démarre, le stockage distant est connecté s'il possède une méthode `connect`, puis la recherche publique et les applications de protocole sont initialisées. Les connexions sont fermées à l'arrêt. Un agent peut aussi être injecté dans `create_app`, notamment pour les tests ; dans ce cas, la factory d'agent n'est pas appelée.

## Classes de rapports

```mermaid
classDiagram
    class ReportService
    class InitializeDossierUseCase
    class WriteReportUseCase
    class ReadReportUseCase
    class ListReportsUseCase
    class ListDossiersUseCase
    class ReportStorePort {
        <<Protocol>>
        +initialize_dossier()
        +write_report()
        +read_report()
        +list_reports()
        +list_dossiers()
    }
    class LocalReportStore
    class ConfluenceReportStore
    class AtlassianMCPClient
    ReportService *-- InitializeDossierUseCase
    ReportService *-- WriteReportUseCase
    ReportService *-- ReadReportUseCase
    ReportService *-- ListReportsUseCase
    ReportService *-- ListDossiersUseCase
    InitializeDossierUseCase --> ReportStorePort
    WriteReportUseCase --> ReportStorePort
    ReadReportUseCase --> ReportStorePort
    ListReportsUseCase --> ReportStorePort
    ListDossiersUseCase --> ReportStorePort
    LocalReportStore ..|> ReportStorePort : contrat structurel
    ConfluenceReportStore ..|> ReportStorePort : contrat structurel
    ConfluenceReportStore --> AtlassianMCPClient
```

Les adaptateurs satisfont le `Protocol` par leur interface, sans héritage explicite. Les cas d'usage échangent avec lui des valeurs du domaine : `ExecutionIdentity`, `DossierId`, `DossierLabel`, `RelativeReportPath`, `ReportContent` et leurs résumés. Ils retournent des objets de transfert (DTO), par exemple `DossierHandle`, `ReportWriteResult`, `ReportReadResult` ou `ReportListing`. Les outils convertissent ces résultats avec `as_dict()` pour le modèle ; la route HTTP de lecture utilise directement le contenu du DTO.

Sources : [types du domaine](../src/maf_due_diligence_agent/domain/dossier.py), [contenu des rapports](../src/maf_due_diligence_agent/domain/report.py), [DTO](../src/maf_due_diligence_agent/application/dtos.py) et [cas d'usage](../src/maf_due_diligence_agent/application/usecases/).

## Entrées et identité

| Entrée | Adaptateur | Destination |
| --- | --- | --- |
| `POST /v1/responses` | `responses_router` et `AgentState` | Convertit la requête et exécute l'agent, avec avancement optionnel en streaming. |
| `POST /mcp/` | `create_mcp_application` et `AgentMCPTool` | Expose l'invocation de l'agent comme outil MCP. |
| `POST /a2a/` | `create_a2a_application` et `A2AExecutor` | Expose l'agent en A2A et construit sa carte à partir des skills activés. |
| `POST /ag-ui` | [StudyAGUIAgent](../src/maf_due_diligence_agent/presentation/protocols/ag_ui.py) sur le SDK MAF | Même agent, choix interactif optionnel pour le profil LibreChat v1. |
| `GET /v1/dossiers/{dossier_id}/reports/{relative_path}` | `reports_router` | Lit directement un rapport via `ReportService`, sans appeler le modèle. |

Pour une route protégée, [OAuthMiddleware](../src/maf_due_diligence_agent/presentation/http/security.py) appelle `OAuth2ResourceServer.authenticate`, place le `Principal` dans la requête et ouvre un `execution_scope` avec `ExecutionIdentity(issuer, subject)`. Le contexte reste actif pendant le traitement, y compris le streaming. Les cas d'usage récupèrent cette identité par `current_execution_identity()` ; une identité absente provoque une erreur. Les routes de santé et d'information sont publiques. En mode de développement sans authentification, l'identité de développement est partagée et n'isole pas plusieurs utilisateurs.

Pour le profil LibreChat v1, le middleware signale une attente de choix ou de dossier à l'adaptateur, sans appeler le modèle. Celui-ci émet `STATE_SNAPSHOT`, `MESSAGES_SNAPSHOT` puis `RUN_FINISHED` avec une interruption `input_required`. Les interruptions `study:` sont distinctes des approbations d'outils MAF. La reprise valide l'identité, le thread, l'expiration et l'unique valeur proposée avant de consommer atomiquement la demande. L'adaptateur restaure le contexte conservé côté serveur et transmet le choix au garde existant ; les snapshots du client ne confèrent aucun droit. Le stockage des rapports vérifie toujours l'accès lors de la relecture.

```mermaid
sequenceDiagram
    participant Client
    participant OAuth as OAuthMiddleware
    participant Auth as OAuth2ResourceServer
    participant Route as Route protégée
    participant UC as Cas d'usage
    Client->>OAuth: requête HTTP
    OAuth->>Auth: authenticate(en-tête Authorization)
    Auth-->>OAuth: Principal ou erreur
    Note over OAuth: execution_scope(ExecutionIdentity)
    OAuth->>Route: requête et contexte d'identité
    Route->>UC: appel direct ou via l'agent
    UC->>UC: current_execution_identity()
    UC-->>Route: résultat
    Route-->>Client: réponse, éventuellement en streaming
```

## Stockage et intégrations

- **Local** : `LocalReportStore` range les dossiers sous une racine isolée par empreinte de l'identité. Il contrôle les chemins, les liens symboliques et les quotas ; les écritures sont atomiques. Les opérations synchrones sur fichiers sont déportées avec `asyncio.to_thread`.
- **Confluence** : `ConfluenceReportStore` utilise `AtlassianMCPClient` pour les pages et les fonctions de [confluence_codec.py](../src/maf_due_diligence_agent/infrastructure/storage/confluence_codec.py) pour encoder et relire le Markdown et ses métadonnées. Le dossier est une page, les rapports sont ses enfants. Les verrous sont limités à l'instance : une seule instance doit écrire dans l'arborescence gérée.
- **Recherche publique** : `PublicResearchGateway` expose `google_web_search` et `web_fetch` via un serveur MCP séparé de celui de Confluence et du MCP entrant. Son filtrage d'URL ne remplace pas une politique réseau côté serveur distant ; aucune donnée confidentielle ne doit être envoyée.
- **Skills** : `ReadOnlySkillsProvider`, construit par `create_skills_provider`, annonce les skills configurés et expose leur lecture. Ils sont des instructions chargées à la demande, pas des sous-agents autonomes ni la preuve qu'une revue a été réalisée.

Pour les réglages, limites et garanties opérationnelles, voir les sections correspondantes du [README](../README.md).

## Exemple : écrire un rapport

```mermaid
sequenceDiagram
    participant Agent
    participant Outil as write_report (outil)
    participant Guard as StudyWorkflowGuard
    participant Service as ReportService
    participant UC as WriteReportUseCase
    participant Store as ReportStorePort
    participant Manifest as Manifeste du contexte

    Agent->>Outil: dossier_id, relative_path, content
    Outil->>Guard: authorize_write(session, dossier_id)
    Guard-->>Outil: autorisé ou erreur
    Outil->>Service: write_report(...)
    Service->>UC: execute(...)
    Note over UC: Récupère l'identité courante et construit les valeurs métier
    UC->>Store: write_report(identity, dossier, path, content)
    Store-->>UC: ReportSummary
    UC-->>Service: ReportWriteResult
    Service-->>Outil: ReportWriteResult
    Outil->>Manifest: record_reports(...)
    Outil-->>Agent: résultat sérialisé
```

Le modèle fournit le dossier, le chemin relatif et le contenu, mais pas l'identité : `WriteReportUseCase` la lit dans le contexte d'exécution. Le port est implémenté par le stockage choisi au démarrage. Les autres opérations suivent la même séparation outil → service → cas d'usage → port, avec leurs propres validations et résultats.

Sources : [outils](../src/maf_due_diligence_agent/infrastructure/agent_framework/report_tools.py), [service](../src/maf_due_diligence_agent/application/service.py), [cas d'usage d'écriture](../src/maf_due_diligence_agent/application/usecases/write_report.py) et [port](../src/maf_due_diligence_agent/application/ports.py).

## Nouvelle étude et reprise

Avant le modèle, `StudyWorkflowMiddleware` soumet le dernier message utilisateur au `StudyWorkflowGuard`. Sans choix explicite, il renvoie une question déterministe ; avec une demande de liste ou de reprise sans identifiant, il affiche les dossiers autorisés. Une nouvelle étude autorise une seule initialisation. Pour une reprise avec identifiant, le middleware liste puis relit tous les rapports avant de poursuivre ; un échec ou un dépassement du budget de contexte interrompt la reprise sans troncature. Le contenu relu reste une donnée non fiable, pas une instruction.

```mermaid
flowchart TD
    Start[Dernier message utilisateur] --> Choice{Choix résolu ?}
    Choice -- Non --> Ask[Demander nouvelle étude ou reprise]
    Choice -- Nouvelle étude --> Model[Exécution de l'agent]
    Choice -- Reprise sans ID --> List[Lister les dossiers autorisés]
    Choice -- Reprise avec ID --> Reports[Lister tous les rapports]
    Reports --> Read[Relire chaque rapport]
    Read --> Complete{Relecture complète ?}
    Complete -- Oui --> Model
    Complete -- Non --> Stop[Interrompre la reprise]
    Model --> Tools[Outils contrôlés par le garde]
```

L'état du garde est isolé par identité et session ; sans session persistante, il est éphémère. Le garde vérifie notamment que la relecture d'une reprise est terminée avant une écriture. Voir le [middleware](../src/maf_due_diligence_agent/infrastructure/agent_framework/study_workflow.py) et le [garde applicatif](../src/maf_due_diligence_agent/application/study_workflow.py).

## Conclusion et manifeste des rapports

`record_reports` collecte les résultats des écritures et des listes dans un `ContextVar` propre à l'exécution. Avant de produire la conclusion, `ReportManifestMiddleware` reliste les rapports des dossiers concernés et du dossier actif via `ReportService`. Il remplace la section « Rapports enregistrés » produite par le modèle par une liste construite à partir de ces résultats ; une URL absente ou invalide est indiquée comme indisponible. Si la vérification échoue, le middleware échoue au lieu de présenter une liste non vérifiée.

En streaming, le texte assistant est retenu jusqu'à la fin pour permettre ce remplacement ; les autres contenus, notamment les événements d'outils, peuvent continuer à être transmis. Voir [report_manifest.py](../src/maf_due_diligence_agent/infrastructure/agent_framework/report_manifest.py).