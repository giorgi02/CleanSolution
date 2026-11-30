---
name: clean-solution-architecture
description: The architectural decisions of the CleanSolution .NET template and the reasoning behind them - layer boundaries (Core.Shared/Domain/Application, Infrastructure.Persistence/Messaging/Documents, Presentation.WebApi/Worker/Mcp), use cases as directly-called Handler classes without a mediator, ports and adapters, specific repositories without unit of work, multiple hosts as complete composition roots, errors as exceptions, validation at each entry point, background work and messaging choices. Use this skill whenever an architectural question comes up in a solution with this layout - where a class, rule, interface or dependency belongs, whether a new project / layer / host / port / library is justified, how a new capability (external system, storage, queue, scheduler, entry point) should be shaped, whether a design or diff respects the layer boundaries, or when the user asks to explain, defend, audit or evolve "our architecture" - even when the skill is not named. Includes a script that checks the boundaries automatically.
---

# CleanSolution: architectural approach

This skill is about **decisions**, not code templates: what this architecture chose, what it rejected, and why - so that a new
design question can be answered the way the project would answer it, not the way a generic Clean Architecture article would.
Several choices here deliberately differ from common practice (no mediator, no unit of work, 400 instead of 404, public
setters on entities). Do not "correct" them toward the textbook; they are the point.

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

Three consequences that are specific to this project:

- **Core.Shared sits *below* the domain.** It is the home of the exception types, `Pagination<T>` and generic helpers, so that
  every layer - including Core.Domain - can use them. Nothing with business meaning goes there.
- **Infrastructure is split by capability, not kept as one project.** Persistence (EF Core / SQL Server), Messaging (everything
  that talks to another system: Kafka, typed HTTP clients, WCF), Documents (MinIO). A host takes only what it needs, and two
  adapters can never grow a dependency on each other - if Messaging needs data, it calls a use case, not Persistence.
- **Projects are named after the layer, not the product** (`Core.Domain`, not `InventoryHub.Core.Domain`); only the `.slnx`
  carries the solution name. Namespace = folder path. This keeps every solution built from the template structurally identical.

### Directory structure

Projects and their directories. The `(Dn)` marks point to the decision in §2 that explains the placement.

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

Every project has a `DependencyInjection.cs` at its root (in the WebApi it is under `Extensions/`), and every host a
`Program.cs` (D10).

Reading the tree: a folder name is part of the namespace, so a file's path states its layer and its role. If a new file does
not fit an existing directory, that is usually a sign it is in the wrong project - resolve it with §4 before creating a
directory. An existing solution may lack the optional projects (Messaging, Documents, Worker, Mcp); follow what is there.

## 2. The decisions

Each decision: what is done, why, and what follows from it. When a situation is not covered, reason from the *why*.

### D1. A use case is a class you call - there is no mediator

A use case is one `abstract` container class (`CreateEmployeeCommand`) holding nested `Request`, `Handler`, optional
`Validator`, optional `Response`, in one file. Callers get `CreateEmployeeCommand.Handler` from DI and call `Handle(request, ct)`.
`IRequest` / `IRequestHandler` are marker interfaces that fix the signature; nothing dispatches on them.

*Why:* MediatR was removed deliberately (commercial license, and "go to definition" on a `Send` call leads nowhere). The nested
layout keeps everything about one use case in one place - a vertical slice inside a layered solution.

*What follows:*
- **There is no pipeline.** Anything a pipeline behavior would do (validation, logging, transactions) is done explicitly at the
  entry point or inside the use case. Do not rebuild a dispatcher, behaviors or decorators around handlers.
- Handlers are registered **explicitly, one line each** in `AddHandlers()` (transient). No assembly scanning for handlers: the
  list is the inventory of what the application can do, and Development's DI validation checks every one at startup.
- Handlers do not call other handlers. Shared logic moves *down* - into an entity method, a repository method, or a service
  behind a port.

### D2. Commands, Queries, Notifications - a split by intent and trigger, not by storage

`Interactors/Commands` change state; `Interactors/Queries` only read (no writes, no publishing); `Interactors/Notifications`
are use cases whose trigger is not an HTTP request - a Kafka message, a cron tick, an in-process queue item.

*Why:* it is CQRS as a code-organisation rule only. Both sides use the same database, the same repositories and the same domain
model; there are no read models, no separate stores. Do not introduce them unless the user asks for that specific step.

*What follows:* a notification must be idempotent when its trigger can repeat (Kafka redelivers); a query can be cached or
exposed as a read-only MCP tool without thinking, because it is guaranteed not to write.

### D3. Entry points are interchangeable thin adapters

A controller action, a Kafka consumer, a cron worker, an in-process queue worker and an MCP tool are all the same thing
architecturally: translate the trigger into a `Request`, run the handler, translate the result. None of them holds business
logic, catches business exceptions for flow control, or talks to a repository.

*Why:* this is what makes one use case reachable from HTTP, a broker, a schedule and an AI agent without duplication - the
template's reason for having three hosts.

*What follows:* when a behaviour is needed "only for the API" or "only for the consumer", first ask whether it is really
business logic (then it belongs in the use case) or really transport (status code, header, offset commit, tool description).

### D4. Validation lives with the use case, and is triggered at the edge of each entry point

Input rules are a FluentValidation `Validator` nested in the use case. Because there is no pipeline (D1), **each entry point is
responsible for running it**: HTTP does it once, globally, in `FluentValidationFilter`; every other entry point calls
`ValidateOrThrowAsync(request, ct)` before the handler.

*Why:* the rules must travel with the use case (so every host enforces the same ones), but the trigger cannot be central
without a dispatcher.

*What follows:* a new kind of entry point is not finished until it validates. Rules that need the loaded entity (state,
ownership, version) belong in the handler, not the validator - the validator sees only the request.

### D5. Failures are exceptions; one place turns them into responses

Use cases signal expected failures by throwing from a small closed hierarchy in Core.Shared:
`ApiValidationException` (400) with subclasses `EntityNotFoundException` (400) and `OperationForbiddenException` (409, stale
version / state conflict). Each carries a `field → messages` dictionary and its own status code. A single translator in the
WebApi (`ExceptionHandler` - an `IExceptionHandler` with `AddProblemDetails` in the current code, a middleware in older
solutions) converts them to RFC 9110 problem details; everything else becomes a 500 without internals, correlated by `traceId`.

*Why:* no `Result<T>` plumbing through every signature, and no controller ever builds an error response - so error shape is
uniform by construction. **Not-found is 400 on purpose**: 404 is reserved for "no such route", so a client can tell a wrong URL
from a wrong id.

*What follows:* no `Result` / `OneOf` types, no `return null` for "missing", no `NotFound()` / `BadRequest()` in controllers, no
try/catch in handlers except in adapters that wrap an external failure into `ApiValidationException`. A new failure category
means a new subclass with its status code - not a second translator. Other hosts translate the same exceptions their own way
(a consumer logs and skips the message; an MCP tool rethrows as `McpException`).

### D6. Ports in Application, adapters in Infrastructure - and Application stays framework-free

Everything outside the process or outside the use case's control is an interface in `Core.Application/Interfaces`
(`Repositories/` for data, `Services/` for the rest): database, broker, object storage, external APIs, **the current user**
(`IActiveUserService`), **the clock** (`TimeProvider`). Core.Application references no ASP.NET Core, EF Core, Kafka, MinIO or
WCF package, and no such type appears in it - an uploaded file crosses the boundary as `FileContent`, never `IFormFile`.

*Why:* the same handler must run in hosts that have no HTTP context (D3). The first framework type in a `Request` breaks that.

*What follows:*
- A port speaks the application's language: domain entities, DTOs, primitives. External contracts (Kafka message shapes, REST
  / WCF models, generated proxies) stay inside the Infrastructure project and are mapped there.
- A port is named for what the use case needs (`IDocumentService.SaveAsync`, `IMessagingService.EmployeeCreated`), not for the
  technology. Replacing MinIO or Kafka must not change a single handler.
- Adapters are `internal`; the only public type of an Infrastructure project is its `DependencyInjection` class.
- `IActiveUserService` is the one port implemented by a *host*, because who "the user" is depends on the entry point: the JWT
  claim in the WebApi, `SystemActiveUserService` in Worker and Mcp.

### D7. Specific repositories, no generic repository, no unit of work

One repository per aggregate/entity, exposing only the methods the use cases call (`CreateAsync`, `ReadAsync`, `FilterAsync`,
`UpdateAsync`, `DeleteAsync`, `CheckAsync`, plus named queries). **Every write method calls `SaveChangesAsync` itself.**
Repositories return entities or `Pagination<TEntity>` - never `IQueryable`, never DTOs.

*Why:* the author tried and deprecated generic `Repository<T>` + `UnitOfWork`: they hide nothing EF Core doesn't already do,
grow into a god-interface, and let query logic leak into handlers. A specific method is a named, reviewable query.

*What follows:*
- **Atomicity is a repository concern.** A use case that must change several entities together gets *one* repository method
  that applies everything and saves once; a transaction, if truly needed, lives inside that method. Transactions are never
  exposed to Core.Application.
- Updates are "read tracked entity → mutate → `UpdateAsync`". `ReadAsync(id)` returns a tracked entity for that reason; list
  methods are untracked.
- Filtering, sorting, paging and `Include` decisions are made in the repository. Mapping to DTOs is done in the handler (Mapster).

### D8. Auditing, soft delete and optimistic concurrency are infrastructure policy, not use-case code

`DataContext.SaveChanges` owns three cross-cutting behaviours for every `AuditableEntity`: stamping `Created/Updated/Deleted`
`At/By`, turning `Remove` into a soft delete (with a global query filter hiding deleted rows), and incrementing `Version`, which
is the concurrency token. Clients send the `Version` they read; a mismatch is `OperationForbiddenException` (409).

*Why:* these rules must hold for every write from every host, so they sit at the single choke point all writes pass through.

*What follows:* handlers never set audit fields or `DeletedAt`; "delete" always means `Remove`. `DataContext` depends on
`IActiveUserService` and `TimeProvider`, so **every host that uses Persistence must register both** (ties into D10). Choosing
a base class is an architectural choice: `BaseEntity` (id only) for reference data, `AuditableEntity` for business data (the
default), `Aggregate` (event-sourced) only when the change history itself is a requirement.

### D9. A pragmatic domain model

Entities have a constructor taking every required value, public get/set properties, and methods only where several fields
must change consistently (`SetLanguages`, `Approve`). Value objects are immutable `record class`es mapped as owned types. The
domain has no data annotations, no EF types, no packages.

*Why:* EF-friendly and readable; ceremony (private setters everywhere, domain services, domain events) is not added until an
invariant actually needs it.

*What follows:* decide where a rule lives by what it needs -

| The rule needs | It lives in |
|---|---|
| only the entity's own data | a method on the entity |
| other entities, ports, the user, the clock | the use case `Handler` |
| only the shape of the input | the use case `Validator` |
| a database-level guarantee (uniqueness, length) | EF configuration, mirrored in the validator so it surfaces as 400, not 500 |

There are no domain events and no domain services by default; a handler orchestrates explicitly.

### D10. Every host is a complete composition root; background loops are opt-in per host

Each project exposes one public `DependencyInjection` class (`AddApplicationLayer`, `AddPersistenceLayer`, `AddMessagingLayer`,
`AddDocumentsLayer`; the WebApi's own is `AddStartup`). A host's `Program.cs` composes them.

*Why it must be complete:* `AddApplicationLayer` registers **all** handlers, and Development validates the container on build.
A host that composes the Application layer but skips an Infrastructure layer some handler depends on crashes at startup - even
if it never runs that use case. So a host calls every `Add{Layer}Layer`, and registers its own `IActiveUserService`.

*Why loops are separate:* a layer method registers **adapters for ports only**. Anything that runs by itself - Kafka consumers,
in-process queue workers, cron jobs - is registered separately (`AddMessagingConsumers()`, `AddHostedService<T>()`) by exactly
**one** host. Otherwise every process that composes the layer would consume the same topic.

*What follows:*
- Lifetimes: handlers transient; `DataContext`, repositories, `IDocumentService`, `IActiveUserService` scoped; Kafka producer,
  `TimeProvider`, storage client, in-process channels singleton.
- A hosted service is a singleton, so it creates a DI scope per message / run and resolves the handler from it. This and the
  other composition code (MVC filters, the scheduler callback, MCP tools that validate) are the **only** places allowed to
  touch `IServiceProvider`; handlers, repositories and adapters use constructor injection only.
- In-process queues (`Channel<T>`) are registered in `AddApplicationLayer` so handlers that write to them can be built in every
  host - but only the host that runs the reader may expose the command that writes.

### D11. Choosing how work leaves the request

| Need | Mechanism | Trade-off accepted |
|---|---|---|
| Don't block the HTTP call; loss on restart is acceptable | command writes to a `Channel<T>`, returns 202 + tracking id; a `BackgroundService` in the same host runs a Notification | in-memory, single process |
| Must survive restarts, or another service must react | Kafka: producer behind `IMessagingService`, consumer → Notification | at-least-once delivery |
| Happens on a schedule | Presentation.Worker + `SlimTaskScheduler` (Cronos) → Notification | one schedule per `BackgroundService`; needs a lock if scaled out |
| An AI agent should call it | Presentation.Mcp tool → the same handler | tool descriptions become part of the contract |

In all four the work itself is an ordinary use case (D3); only the trigger differs.

**Messaging has no outbox.** The order inside a handler is fixed instead: load and check → change state → persist → *then*
side effects (publish, upload, external call). A failed save never emits an event; a failed publish after a save is tolerated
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

Controllers and handlers contain none of it. A new cross-cutting behaviour gets a new single home (filter if it needs MVC
context, middleware if it must see every request, `DataContext` if it concerns every write) - never a copy per controller.

### D13. Configuration fails fast

Required values are read with `configuration.GetString("Section:Key")`, which throws when missing, at registration time. Every
key read in code exists in appsettings under the same path; secrets come from user-secrets / environment. One key serves all
its uses (an external service's base URL feeds both its `HttpClient` and its health check).

## 3. What is deliberately absent

Before proposing any of these, know that it was considered and left out; propose it only as an explicit, separate decision.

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

1. **Is it a new behaviour of the system?** → a use case (D1/D2). Pick Command / Query / Notification by intent and trigger.
2. **Does it need something outside the process?** → a port in `Core.Application/Interfaces` named for the need (D6), an
   `internal` adapter in an Infrastructure project, registered in that project's `Add{Layer}Layer`.
3. **Which Infrastructure project?** Database → Persistence. Another system (broker, REST, WCF, e-mail gateway) → Messaging.
   Object storage → Documents. **A new project** only for a genuinely new capability with its own heavy dependency (search
   engine, distributed cache, payment SDK): `Infrastructure.<Capability>`, referencing only Core.Application, with its own
   `DependencyInjection` and config section - and every host must then compose it (D10).
4. **Is it a new way in?** → an adapter in an existing host (controller, consumer, worker, MCP tool) that validates and calls
   the handler (D3/D4). **A new host** (`Presentation.<Name>`) only for a new process with its own lifecycle or scaling; it must
   be a complete composition root with its own `IActiveUserService`.
5. **Does it run by itself?** → decide which single host owns the loop (D10) and which mechanism from D11.
6. **Does it apply to everything?** → find its single home (D12); do not sprinkle it.
7. **Does it need a new library?** Check §3 first. Prefer what the solution already uses; put the package in the outermost
   project that needs it, never in Core unless it is a pure abstraction.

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

Exit code 0 = clean, 1 = errors (or warnings with `--strict`), 2 = not a solution of this shape. Run it before an
architecture review and after any change that adds a project, package, port, handler or hosted service. Findings are leads from
pattern matching: open the location and confirm before reporting or fixing. It cannot see semantic rules (D3, D5, D7, D11) -
those still need reading the code.

## 6. Working in an existing solution

The reference repository itself still carries deviations from these decisions (for example `IFormFile` and a service locator in
`CreateEmployeeCommand`, the Kafka consumer registered inside `AddMessagingLayer`, a Worker host that registers one handler by
hand, audit logic commented out in `DataContext`, leftover resx localization) - the script lists the mechanical ones. Treat
existing code as evidence of *intent*, not as a model to copy:

- New code follows the decisions above even when the neighbouring code does not.
- A few building blocks the decisions name may not exist in a given solution yet: `ValidateOrThrowAsync` (D4), `FileContent`
  (D6), `SystemActiveUserService` (D6, D10), `AddMessagingConsumers` (D10). Check before relying on one; when it is missing,
  create it in the place the directory structure gives it as part of the change that first needs it, and say so.
- Keep the names the solution already uses (`AddApplicatonLayer`, `CrosExpression`, ...) - a rename is a separate change.
- Fixing an existing deviation is a separate, announced change, never a side effect of a feature.
- If the user wants to depart from a decision, that is their call: say which decision it touches and what it costs (usually:
  a use case stops being runnable from every host), then do it consistently.
