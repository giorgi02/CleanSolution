---
name: clean-solution-architecture
description: A reusable .NET Clean Architecture ("CleanSolution" style) - layers Core.Shared/Domain/Application, Infrastructure.Persistence/Messaging/Documents, Presentation.WebApi/Worker/Mcp; use cases as directly-called Handler classes (no mediator); ports and adapters; specific repositories (no unit of work); hosts as complete composition roots; errors as exceptions; validation at each entry point - the decisions, their reasons, the directory structure and a boundary-check script. Use this skill whenever something new is about to be created in a .NET solution - a new solution or service, a new project (csproj), or a new file or folder (a class, interface, use case, controller, repository, configuration, directory) - to decide where it goes, what it is called and what it may reference - also for questions about where a class, rule, interface or dependency belongs, or whether a design respects the layer boundaries - even when the skill is not named. It is guidance, not enforcement - in a project that is written differently, the project's own conventions and the user's wishes win.
---

# CleanSolution: architectural approach

A project-independent architecture for .NET services, stated as **decisions** - what it chooses, what it rejects, and why -
not as code templates. Several choices deliberately differ from common practice (no mediator, no unit of work, 400 instead of
404, public setters on entities); apply those too rather than drifting back to the textbook.

Names such as `Employee`, `Position`, `IHrPortalServices` are illustrations. Kafka, MinIO, SQL Server, WCF and MCP are the
default technologies; others may fill the same roles without changing anything below.

## When and how to use this skill

Use it whenever something new is created:

| Creating | Do |
|---|---|
| a solution / service | §1 for the shape, §2 for the decisions, §7 for the steps |
| a project in an existing solution | pick its layer and name (`Core.*`, `Infrastructure.<Capability>`, `Presentation.<Host>`); give it only the references §1 allows and its own `DependencyInjection`; compose it in the hosts (D10). §4 steps 3-4 say whether it is justified at all |
| a file or folder | find its place in the tree (§1) first: project, directory, name. §4 when the place is not obvious. A new directory only when nothing in the tree fits |

It also answers "where does this belong?" and review questions, when asked.

**This skill advises; it never blocks.** Precedence: what the user asks > the project's conventions > the defaults here.

In an existing project that is written differently - a mediator, a generic repository, `Result<T>`, one Infrastructure
project, other folder names, another layering:

- Do the task in **that project's style**; consistency inside one codebase outweighs conformance to this document.
- Do not refuse, lecture, refactor toward this architecture, or report differences as defects. A difference that really
  matters for the task gets one sentence; then carry on the project's way.
- Run the boundary script or list deviations only when asked for a review or a comparison.
- Take only what fits without friction (for example rule placement in D9, the trade-offs in D11).

Where a project follows this architecture only partly, follow it where the project does. The imperative wording below
("never", "do not") binds solutions built with this architecture, not projects that made other choices.

## 1. Shape of the solution

```
Presentation.WebApi      Presentation.Worker      Presentation.Mcp          hosts = entry points + composition roots
        │                        │                       │
        ▼                        ▼                       ▼
Infrastructure.Persistence   Infrastructure.Messaging   Infrastructure.Documents     adapters, one project per capability
        └────────────────────────┬─────────────────────────┘
                                 ▼
                          Core.Application        use cases, DTOs, ports (interfaces), validators, mapping
                                 ▼
                            Core.Domain           entities, value objects, enums
                                 ▼
                            Core.Shared           exceptions, Pagination<T>, extensions, helpers - no business meaning
```

Allowed project references - anything else is a boundary violation:

| Project | May reference |
|---|---|
| Core.Shared | nothing |
| Core.Domain | Core.Shared only, and **no NuGet packages** |
| Core.Application | Core.Domain, Core.Shared |
| Infrastructure.* | Core.Application only - never another Infrastructure project, never Presentation |
| Presentation.* | Core.Application + the Infrastructure projects it hosts - never another Presentation project |

Particular to this architecture:

- **Core.Shared sits *below* the domain**, so every layer - Core.Domain included - can use the exception types,
  `Pagination<T>` and generic helpers. Nothing with business meaning goes there.
- **Infrastructure is split by capability**: Persistence (EF Core / SQL Server), Messaging (everything that talks to another
  system: Kafka, typed HTTP clients, WCF), Documents (MinIO). A host takes only what it needs, and adapters cannot depend on
  each other - if Messaging needs data, it calls a use case, not Persistence.
- **Projects are named after the layer, not the product** (`Core.Domain`, not `InventoryHub.Core.Domain`); only the `.slnx`
  carries the solution name. Namespace = folder path. Every solution built this way is structurally identical.

### Directory structure

`(Dn)` points to the decision in §2 that explains the placement.

```
<Name>.slnx                           solution folders: /Core/, /Infrastructure/, /Presentation/
│
├── Core/
│   ├── Core.Shared/                  below the domain; no business meaning
│   │   ├── Exceptions/               the exception hierarchy that becomes 400 / 409 (D5)
│   │   ├── Extensions/               generic extension methods
│   │   └── Helpers/                  generic helpers
│   │
│   ├── Core.Domain/                  no packages, references Core.Shared only (D9)
│   │   ├── Basics/                   entity base classes (D8)
│   │   ├── Models/                   entities and value objects
│   │   └── Enums/
│   │
│   └── Core.Application/             framework-free (D6)
│       ├── Interactors/              the use cases (D1)
│       │   ├── Commands/             change state
│       │   ├── Queries/              only read
│       │   └── Notifications/        triggered by a message, a schedule or a queue (D2)
│       ├── Interfaces/               the ports (D6)
│       │   ├── Repositories/         data ports (D7)
│       │   └── Services/             every other port: user, storage, messaging, external APIs
│       ├── DTOs/                     use case inputs and outputs
│       └── Commons/                  mapping config, validation helper, shared application types
│
├── Infrastructure/                   each project references only Core.Application; types are internal (D6)
│   ├── Infrastructure.Persistence/   EF Core / SQL Server
│   │   ├── Configurations/           one EF configuration per entity
│   │   ├── Implementations/          repositories (D7)
│   │   ├── Seeds/
│   │   ├── Models/                   persistence-only types
│   │   └── Migrations/               generated by dotnet ef only
│   │
│   ├── Infrastructure.Messaging/     everything that talks to another system
│   │   ├── Producers/                Kafka producers
│   │   ├── Consumers/                Kafka consumers → Notifications (D10, D11)
│   │   ├── RequestServices/          typed HTTP / WCF client adapters
│   │   ├── Helpers/                  correlation handler, endpoint maps, WCF configuration
│   │   ├── Models/                   external message / API contracts - never in Core.Domain
│   │   └── Connected Services/       generated WCF proxies
│   │
│   └── Infrastructure.Documents/     object storage (MinIO)
│       ├── Implementations/
│       └── Models/                   settings
│
└── Presentation/                     hosts: thin entry points + composition roots (D3, D10)
    ├── Presentation.WebApi/          HTTP API
    │   ├── Controllers/
    │   ├── Extensions/               everything cross-cutting (D12)
    │   │   ├── Attributes/           MVC filters used as attributes
    │   │   ├── Middlewares/          exception handling, correlation
    │   │   └── Services/             host services and framework setup
    │   ├── Workers/                  in-process queue readers → Notifications (D11)
    │   └── wwwroot/
    │
    ├── Presentation.Worker/          cron jobs → Notifications (D11)
    │
    └── Presentation.Mcp/             MCP server
        └── Tools/                    MCP tools → handlers
```

Every project has a `DependencyInjection.cs` at its root (the WebApi's is under `Extensions/`); every host has a `Program.cs`
(D10). A file's path states its layer and role, so a file that fits no existing directory is usually in the wrong project -
resolve it with §4 before creating a directory. The optional projects (Messaging, Documents, Worker, Mcp) may be absent;
follow what is there.

## 2. The decisions

Each decision: what is done, why, and what follows. When a situation is not covered, reason from the *why*.

### D1. A use case is a class you call - there is no mediator

A use case is one `abstract` container class (`CreateEmployeeCommand`) in one file, with nested `Request`, `Handler`, optional
`Validator` and optional `Response`. Callers resolve `CreateEmployeeCommand.Handler` from DI and call `Handle(request, ct)`.
`IRequest` / `IRequestHandler` only fix the signature; nothing dispatches on them.

*Why:* MediatR was removed deliberately (commercial license; "go to definition" on a `Send` call leads nowhere). Nesting keeps
one use case in one place - a vertical slice inside a layered solution.

*What follows:*
- **No pipeline.** What a pipeline behavior would do (validation, logging, transactions) is done explicitly, at the entry
  point or in the use case. Do not rebuild a dispatcher, behaviors or decorators around handlers.
- Handlers are registered **explicitly, one line each** in `AddHandlers()` (transient), with no assembly scanning: the list is
  the inventory of what the application can do, and Development's DI validation checks every one at startup.
- Handlers do not call other handlers. Shared logic moves *down* - into an entity method, a repository method, or a service
  behind a port.

### D2. Commands, Queries, Notifications - a split by intent and trigger, not by storage

`Interactors/Commands` change state; `Queries` only read (no writes, no publishing); `Notifications` are use cases whose
trigger is not an HTTP request - a Kafka message, a cron tick, an in-process queue item.

*Why:* CQRS as code organisation only: one database, one set of repositories, one domain model. No read models or separate
stores unless the user asks for that specific step.

*What follows:* a notification is idempotent when its trigger can repeat (Kafka redelivers); a query can be cached or exposed
as a read-only MCP tool without a second thought, because it cannot write.

### D3. Entry points are interchangeable thin adapters

A controller action, a Kafka consumer, a cron worker, an in-process queue worker and an MCP tool all do the same three things:
translate the trigger into a `Request`, run the handler, translate the result. None holds business logic, catches business
exceptions for flow control, or talks to a repository.

*Why:* one use case is reachable from HTTP, a broker, a schedule and an AI agent without duplication - the reason for having
several hosts.

*What follows:* a behaviour wanted "only for the API" or "only for the consumer" is either business logic (it belongs in the
use case) or transport (status code, header, offset commit, tool description) - decide which before placing it.

### D4. Validation lives with the use case, and is triggered at the edge of each entry point

Input rules are a FluentValidation `Validator` nested in the use case. With no pipeline (D1), **each entry point runs it**:
HTTP once, globally, in `FluentValidationFilter`; every other entry point calls `ValidateOrThrowAsync(request, ct)` before
the handler.

*Why:* the rules travel with the use case, so every host enforces the same ones; the trigger cannot be central without a
dispatcher.

*What follows:* a new kind of entry point is not finished until it validates. The validator sees only the request, so rules
that need the loaded entity (state, ownership, version) belong in the handler.

### D5. Failures are exceptions; one place turns them into responses

Expected failures are thrown from a small closed hierarchy in Core.Shared: `ApiValidationException` (400) with subclasses
`EntityNotFoundException` (400) and `OperationForbiddenException` (409: stale version, state conflict). Each carries a
`field → messages` dictionary and its own status code. A single translator in the WebApi (`ExceptionHandler` - an
`IExceptionHandler` with `AddProblemDetails`, or a middleware in older solutions) converts them to RFC 9110 problem details;
everything else becomes a 500 without internals, correlated by `traceId`.

*Why:* no `Result<T>` plumbing through every signature, and no controller builds an error response - the error shape is
uniform by construction. **Not-found is 400 on purpose**: 404 is reserved for "no such route", so a client can tell a wrong
URL from a wrong id.

*What follows:*
- No `Result` / `OneOf` types, no `return null` for "missing", no `NotFound()` / `BadRequest()` in controllers.
- No try/catch in handlers. Only an adapter catches, to wrap an external failure into `ApiValidationException`.
- A new failure category is a new subclass with its status code - not a second translator.
- Other hosts translate the same exceptions their own way: a consumer logs and skips the message; an MCP tool rethrows as
  `McpException`.

### D6. Ports in Application, adapters in Infrastructure - and Application stays framework-free

Everything outside the process or outside the use case's control is an interface in `Core.Application/Interfaces`
(`Repositories/` for data, `Services/` for the rest): database, broker, object storage, external APIs, **the current user**
(`IActiveUserService`), **the clock** (`TimeProvider`). Core.Application references no ASP.NET Core, EF Core, Kafka, MinIO or
WCF package and uses no such type - an uploaded file crosses the boundary as `FileContent`, never `IFormFile`.

*Why:* the same handler must run in hosts that have no HTTP context (D3). The first framework type in a `Request` breaks that.

*What follows:*
- A port speaks the application's language: domain entities, DTOs, primitives. External contracts (Kafka message shapes, REST
  / WCF models, generated proxies) stay inside the Infrastructure project and are mapped there.
- A port is named for the need (`IDocumentService.SaveAsync`, `IMessagingService.EmployeeCreated`), not the technology:
  replacing MinIO or Kafka must not change a single handler.
- Adapters are `internal`; the only public type of an Infrastructure project is its `DependencyInjection` class.
- `IActiveUserService` is the one port implemented by a *host*, because "the user" depends on the entry point: the JWT claim
  in the WebApi, `SystemActiveUserService` in Worker and Mcp.

### D7. Specific repositories, no generic repository, no unit of work

One repository per aggregate/entity, exposing only the methods the use cases call (`CreateAsync`, `ReadAsync`, `FilterAsync`,
`UpdateAsync`, `DeleteAsync`, `CheckAsync`, plus named queries). **Every write method calls `SaveChangesAsync` itself.**
Repositories return entities or `Pagination<TEntity>` - never `IQueryable`, never DTOs.

*Why:* generic `Repository<T>` + `UnitOfWork` were tried and dropped: they hide nothing EF Core doesn't already do, grow into
a god-interface, and let query logic leak into handlers. A specific method is a named, reviewable query.

*What follows:*
- **Atomicity is a repository concern.** Entities that must change together get *one* repository method that applies
  everything and saves once; a transaction, if truly needed, lives inside that method and is never exposed to
  Core.Application.
- An update is "read tracked entity → mutate → `UpdateAsync`", so `ReadAsync(id)` returns a tracked entity; list methods are
  untracked.
- Filtering, sorting, paging and `Include` are decided in the repository; mapping to DTOs is done in the handler (Mapster).

### D8. Auditing, soft delete and optimistic concurrency are infrastructure policy, not use-case code

`DataContext.SaveChanges` does three things for every `AuditableEntity`: stamps `Created/Updated/Deleted` `At/By`; turns
`Remove` into a soft delete (a global query filter hides deleted rows); increments `Version`, the concurrency token. Clients
send the `Version` they read; a mismatch is `OperationForbiddenException` (409).

*Why:* these rules must hold for every write from every host, so they sit at the single choke point all writes pass through.

*What follows:*
- Handlers never set audit fields or `DeletedAt`; "delete" always means `Remove`.
- `DataContext` depends on `IActiveUserService` and `TimeProvider`, so **every host that uses Persistence must register
  both** (D10).
- The base class is an architectural choice: `BaseEntity` (id only) for reference data, `AuditableEntity` for business data
  (the default), `Aggregate` (event-sourced) only when the change history itself is a requirement.

### D9. A pragmatic domain model

Entities have a constructor taking every required value, public get/set properties, and methods only where several fields
must change consistently (`SetLanguages`, `Approve`). Value objects are immutable `record class`es mapped as owned types. The
domain has no data annotations, no EF types, no packages - and, by default, no domain events and no domain services: a handler
orchestrates explicitly.

*Why:* EF-friendly and readable; ceremony (private setters everywhere, domain services, domain events) is not added until an
invariant actually needs it.

*What follows:* a rule lives where its inputs are -

| The rule needs | It lives in |
|---|---|
| only the entity's own data | a method on the entity |
| other entities, ports, the user, the clock | the use case `Handler` |
| only the shape of the input | the use case `Validator` |
| a database-level guarantee (uniqueness, length) | EF configuration, mirrored in the validator so it surfaces as 400, not 500 |

### D10. Every host is a complete composition root; background loops are opt-in per host

Each project exposes one public `DependencyInjection` class (`AddApplicationLayer`, `AddPersistenceLayer`, `AddMessagingLayer`,
`AddDocumentsLayer`; the WebApi's own is `AddStartup`). A host's `Program.cs` composes them.

*Why it must be complete:* `AddApplicationLayer` registers **all** handlers, and Development validates the container on build.
A host that skips an Infrastructure layer some handler depends on crashes at startup - even if it never runs that use case.
So a host calls every `Add{Layer}Layer` and registers its own `IActiveUserService`.

*Why loops are separate:* a layer method registers **adapters for ports only**. Anything that runs by itself - Kafka consumers,
in-process queue workers, cron jobs - is registered separately (`AddMessagingConsumers()`, `AddHostedService<T>()`) by exactly
**one** host; otherwise every process that composes the layer would consume the same topic.

*What follows:*
- Lifetimes: handlers transient; `DataContext`, repositories, `IDocumentService`, `IActiveUserService` scoped; Kafka producer,
  `TimeProvider`, storage client, in-process channels singleton.
- A hosted service is a singleton, so it creates a DI scope per message / run and resolves the handler from it. That and the
  other composition code (MVC filters, the scheduler callback, MCP tools that validate) are the **only** places allowed to
  touch `IServiceProvider`; handlers, repositories and adapters use constructor injection only.
- In-process queues (`Channel<T>`) are registered in `AddApplicationLayer`, so handlers that write to them can be built in
  every host - but only the host that runs the reader may expose the command that writes.

### D11. Choosing how work leaves the request

| Need | Mechanism | Trade-off accepted |
|---|---|---|
| Don't block the HTTP call; loss on restart is acceptable | command writes to a `Channel<T>`, returns 202 + tracking id; a `BackgroundService` in the same host runs a Notification | in-memory, single process |
| Must survive restarts, or another service must react | Kafka: producer behind `IMessagingService`, consumer → Notification | at-least-once delivery |
| Happens on a schedule | Presentation.Worker + `SlimTaskScheduler` (Cronos) → Notification | one schedule per `BackgroundService`; needs a lock if scaled out |
| An AI agent should call it | Presentation.Mcp tool → the same handler | tool descriptions become part of the contract |

In all four the work itself is an ordinary use case (D3); only the trigger differs.

**Messaging has no outbox.** The order inside a handler is fixed instead: load and check → change state → persist → *then*
side effects (publish, upload, external call). A failed save never emits an event; a failed publish after a save is tolerated,
and consumers are idempotent. Events are explicit message contracts keyed by entity id (ordering per entity), one port method
per business event. Do not add an outbox, saga or message-bus abstraction (MassTransit etc.) unless asked.

### D12. Cross-cutting concerns have exactly one home each

| Concern | Home |
|---|---|
| Exception → response | `ExceptionHandler` (D5) |
| Validation trigger (HTTP) | global `FluentValidationFilter` |
| Request / response logging | global `ActionLoggingAttribute` (+ `Skip*Logging` opt-outs) |
| Correlation id | `CorrelationMiddleware` in, `CorrelationDelegatingHandler` out |
| Audit / soft delete / version | `DataContext.SaveChanges` (D8) |
| Auth | JWT bearer + fallback policy (optional), `ApiKeyAuthenticationAttribute` for service-to-service |
| Versioning, OpenAPI, rate limit, CORS, compression, health | `AddStartup` in the WebApi |

Controllers and handlers contain none of it. A new cross-cutting behaviour gets one new home - a filter if it needs MVC
context, a middleware if it must see every request, `DataContext` if it concerns every write - never a copy per controller.

### D13. Configuration fails fast

Required values are read at registration time with `configuration.GetString("Section:Key")`, which throws when the key is
missing. Every key read in code exists in appsettings under the same path; secrets come from user-secrets / environment. One
key serves all its uses (an external service's base URL feeds both its `HttpClient` and its health check).

## 3. What is deliberately absent

Each was considered and left out; propose one only as an explicit, separate decision.

| Not here | Instead |
|---|---|
| MediatR / any dispatcher, pipeline behaviors | direct `Handler.Handle` calls (D1) |
| AutoMapper | Mapster `.Adapt<T>()`, explicit config only for computed members |
| Generic `Repository<T>`, `UnitOfWork`, `IQueryable` in Application | specific repositories (D7) |
| `Result<T>` / error codes | exceptions + one translator (D5) |
| Outbox, sagas, MassTransit, domain events | save-then-publish, idempotent consumers (D11) |
| Read models / separate query store | one model, split by folder (D2) |
| Minimal APIs | versioned controllers |
| Localization (`IStringLocalizer`, resx) | English messages inline |
| A single `Infrastructure` project; a `Common`/`Utils` project | capability projects; Core.Shared |

## 4. Answering "how should we add X?"

1. **A new behaviour of the system?** → a use case (D1/D2): Command / Query / Notification by intent and trigger.
2. **Needs something outside the process?** → a port in `Core.Application/Interfaces` named for the need (D6), an `internal`
   adapter in an Infrastructure project, registered in that project's `Add{Layer}Layer`.
3. **Which Infrastructure project?** Database → Persistence. Another system (broker, REST, WCF, e-mail gateway) → Messaging.
   Object storage → Documents. **A new project** only for a genuinely new capability with its own heavy dependency (search
   engine, distributed cache, payment SDK): `Infrastructure.<Capability>`, referencing only Core.Application, with its own
   `DependencyInjection` and config section - and every host must then compose it (D10).
4. **A new way in?** → an adapter in an existing host (controller, consumer, worker, MCP tool) that validates and calls the
   handler (D3/D4). **A new host** (`Presentation.<Name>`) only for a new process with its own lifecycle or scaling; it must
   be a complete composition root with its own `IActiveUserService`.
5. **Runs by itself?** → pick the single host that owns the loop (D10) and the mechanism (D11).
6. **Applies to everything?** → find its single home (D12); do not sprinkle it.
7. **Needs a new library?** Check §3 first. Prefer what the solution already uses; put the package in the outermost project
   that needs it, never in Core unless it is a pure abstraction.

When trade-offs remain, state the option the architecture favours, the reason (from the *why* above), and what would have to
be true to choose differently.

## 5. Checking the boundaries

```bash
python <skill-dir>/scripts/check_architecture.py --root <solution-folder> [--strict]
```

Python 3, standard library only, no build required. It reports, with `file:line`:

| Rule | Checks |
|---|---|
| REF | project references follow §1 |
| PKG | no packages in Core.Domain; no ASP.NET Core / EF Core / Kafka / MinIO / WCF packages in Core; no MediatR / AutoMapper anywhere |
| SRC | no such namespaces or types (`IFormFile`, `HttpContext`, `DbContext`; `IQueryable` as a warning) in Core source |
| UC | every `Handler` is registered; no service locator in use cases; queries do not write |
| PORT | every repository / service port has a registered implementation |
| VIS | Infrastructure types are `internal` |
| HOST | no `AddHostedService` inside an `Add{Layer}Layer`; hosts that compose Application compose every Infrastructure layer; no hand-registered handlers in hosts |

Exit code 0 = clean, 1 = errors (or warnings with `--strict`), 2 = not a solution of this shape.

- **When:** after creating a solution, before an architecture review, and after a change that adds a project, package, port,
  handler or hosted service. In a project that is written differently, only when the user asks.
- **Findings are leads** from pattern matching: open the location and confirm before reporting or fixing.
- **Blind spots:** the semantic rules (D3, D5, D7, D11) still need reading the code.

## 6. Working in an existing solution

Look first at what is there: the project list and references, one use case, one `DependencyInjection.cs`, one entry point.

| The project | Do |
|---|---|
| follows this architecture | New code follows the decisions above. Keep the names the solution already uses (method names, config keys, folder names, even misspelled ones); a rename is a separate change |
| follows it with deviations (a framework type in a use case, a service locator in a handler, a background loop registered inside a layer method, ...) | Write the new code the intended way where that does not clash with its surroundings; leave the existing code alone; mention the deviation only if it affects the task. Fixing it is a separate change the user decides on |
| is written differently | Its conventions win - see "When and how to use this skill" |

Building blocks the decisions name may not exist yet in a given solution: `ValidateOrThrowAsync` (D4), `FileContent` (D6),
`SystemActiveUserService` (D6, D10), `AddMessagingConsumers` (D10), `GetString` (D13). Check before relying on one; when it
is missing, create it where the directory structure puts it, as part of the change that first needs it, and say so.

If the user wants to depart from a decision, that is their call. Say once which decision it touches and what it costs
(usually: a use case stops being runnable from every host), then do it their way, consistently.

## 7. Creating a new solution

1. **Agree on the scope**: the solution name and which optional projects are needed - Infrastructure.Messaging,
   Infrastructure.Documents, Presentation.Worker, Presentation.Mcp. Core.Shared, Core.Domain, Core.Application,
   Infrastructure.Persistence and Presentation.WebApi are always there. Create only what is needed now; the rest can be added
   later without touching existing code.
2. **Create the projects** with the `dotnet` CLI, named after the layer (§1), in the `Core/`, `Infrastructure/`,
   `Presentation/` folders with matching solution folders: class libraries for Core and Infrastructure, `webapi` (controllers)
   for the WebApi and Mcp hosts, `worker` for the Worker. Same target framework everywhere, nullable and implicit usings on.
3. **Add project references** exactly as the table in §1 allows, and packages in the outermost project that needs them.
4. **Create the directories** from the tree in §1 as they become needed - no empty placeholder folders.
5. **Lay the foundation before the first feature**:

   | Project | Foundation |
   |---|---|
   | Core.Shared | the exception hierarchy, `Pagination<T>` |
   | Core.Domain | entity base classes |
   | Core.Application | `IRequest` / `IRequestHandler`, `IActiveUserService`, `ValidateOrThrowAsync`, `AddApplicationLayer` with an empty `AddHandlers()` |
   | Infrastructure.Persistence | `DataContext` with the audit / soft-delete / version policy, `AddPersistenceLayer` |
   | Presentation.WebApi | `AddStartup`, the exception translator, the validation filter, the middleware order |
   | every host | a complete composition root (D10) |

6. **Add the first feature** inside-out with §4: domain → port → adapter → use case → entry point → registration.
7. **Verify**: `dotnet build`, then the script from §5 - a new solution should report nothing.
