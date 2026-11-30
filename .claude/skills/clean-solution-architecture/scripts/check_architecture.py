#!/usr/bin/env python3
"""Check a CleanSolution-style .NET solution against its architecture rules.

Static checks only (no build, no dependencies beyond the Python 3 standard library):

  REF   project references follow the layer direction
  PKG   Core projects stay free of framework / infrastructure packages; banned libraries
  SRC   Core source files do not use ASP.NET Core / EF Core / Kafka / MinIO / WCF types
  UC    every use-case Handler is registered; handlers do not use a service locator;
        queries do not write
  PORT  every repository / service port has a registered implementation
  VIS   Infrastructure implementations are internal
  HOST  background loops are not registered inside Add{Layer}Layer; every host that
        composes the Application layer also composes every Infrastructure layer

Usage:
  python check_architecture.py [--root <solution-folder>] [--strict]

Exit code: 0 = no errors, 1 = errors found (or warnings with --strict), 2 = not a solution.
A finding is a lead: read the code at the reported location before changing anything.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {"bin", "obj", ".git", ".vs", ".claude", "node_modules", "Migrations", "Connected Services"}

# Packages that must never be referenced by a Core project.
CORE_FORBIDDEN_PACKAGES = re.compile(
    r"^(Microsoft\.AspNetCore|Microsoft\.EntityFrameworkCore|Confluent\.|Minio|System\.ServiceModel)"
)
# Libraries removed from this architecture on purpose.
BANNED_PACKAGES = re.compile(r"^(MediatR|AutoMapper)(\.|$)")

# Namespaces / types that must not appear in Core source files.
CORE_FORBIDDEN_USINGS = re.compile(
    r"^\s*(?:global\s+)?using\s+(?:static\s+)?"
    r"(Microsoft\.AspNetCore|Microsoft\.EntityFrameworkCore|Confluent\.|Minio|System\.ServiceModel|Infrastructure\.|Presentation\.)"
)
CORE_FORBIDDEN_TYPES = re.compile(r"\b(IFormFile|HttpContext|IHttpContextAccessor|DbContext)\b")
CORE_QUERYABLE = re.compile(r"\bIQueryable\s*<")


@dataclass
class Finding:
    severity: str  # "ERROR" | "WARN"
    rule: str
    location: str
    message: str


class Checker:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.findings: list[Finding] = []
        self.projects: dict[str, Path] = {}  # project name -> csproj path

    # ------------------------------------------------------------------ helpers

    def add(self, severity: str, rule: str, path: Path | None, line: int | None, message: str) -> None:
        location = "-"
        if path is not None:
            location = path.relative_to(self.root).as_posix()
            if line:
                location += f":{line}"
        self.findings.append(Finding(severity, rule, location, message))

    def files(self, folder: Path, pattern: str = "*.cs"):
        if not folder.is_dir():
            return
        for path in sorted(folder.rglob(pattern)):
            if SKIP_DIRS.isdisjoint(path.relative_to(self.root).parts):
                yield path

    @staticmethod
    def read(path: Path) -> str:
        """File text with // comment lines blanked (line numbers preserved), so dead code is not reported."""
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if path.suffix != ".cs":
            return text
        return "\n".join("" if line.lstrip().startswith("//") else line for line in text.splitlines())

    def project_dir(self, name: str) -> Path | None:
        csproj = self.projects.get(name)
        return csproj.parent if csproj else None

    def projects_of(self, layer: str) -> list[str]:
        return sorted(name for name in self.projects if name.startswith(layer + "."))

    # ------------------------------------------------------------------ checks

    def discover(self) -> bool:
        for csproj in self.files(self.root, "*.csproj"):
            self.projects[csproj.stem] = csproj
        return any(name.startswith("Core.") for name in self.projects)

    def check_references(self) -> None:
        for name, csproj in self.projects.items():
            text = self.read(csproj)
            layer = name.split(".")[0]

            for number, line in enumerate(text.splitlines(), 1):
                match = re.search(r'<ProjectReference\s+Include="([^"]+)"', line)
                if match:
                    target = Path(match.group(1).replace("\\", "/")).stem
                    problem = self.reference_problem(name, layer, target)
                    if problem:
                        self.add("ERROR", "REF", csproj, number, f"{name} -> {target}: {problem}")

                match = re.search(r'<PackageReference\s+Include="([^"]+)"', line)
                if match:
                    package = match.group(1)
                    if BANNED_PACKAGES.match(package):
                        self.add("ERROR", "PKG", csproj, number,
                                 f"{package} is banned: use cases are called directly and mapping is Mapster")
                    elif name == "Core.Domain":
                        self.add("ERROR", "PKG", csproj, number,
                                 f"Core.Domain must have no packages (found {package})")
                    elif layer == "Core" and CORE_FORBIDDEN_PACKAGES.match(package):
                        self.add("ERROR", "PKG", csproj, number,
                                 f"{name} must stay framework-free (found {package}); "
                                 "declare a port in Core.Application/Interfaces and implement it outside Core")

    @staticmethod
    def reference_problem(name: str, layer: str, target: str) -> str | None:
        target_layer = target.split(".")[0]
        if name == "Core.Shared":
            return "Core.Shared references no project"
        if name == "Core.Domain":
            return None if target == "Core.Shared" else "Core.Domain may reference only Core.Shared"
        if layer == "Core":
            return None if target_layer == "Core" else "Core never references Infrastructure or Presentation"
        if layer == "Infrastructure":
            if target_layer == "Infrastructure":
                return "Infrastructure projects never reference each other (go through a port in Core.Application)"
            if target_layer == "Presentation":
                return "Infrastructure never references Presentation"
            return None
        if layer == "Presentation":
            return "hosts never reference each other" if target_layer == "Presentation" else None
        return None

    def check_core_sources(self) -> None:
        for name in self.projects_of("Core"):
            for path in self.files(self.project_dir(name)):
                for number, line in enumerate(self.read(path).splitlines(), 1):
                    match = CORE_FORBIDDEN_USINGS.match(line)
                    if match:
                        self.add("ERROR", "SRC", path, number,
                                 f"{name} uses namespace {match.group(1).rstrip('.')}*; Core stays framework-free")
                        continue
                    match = CORE_FORBIDDEN_TYPES.search(line)
                    if match and name != "Core.Shared":
                        self.add("ERROR", "SRC", path, number,
                                 f"{match.group(1)} in {name}; keep HTTP / EF types in Presentation / Infrastructure")
                    elif name == "Core.Application" and CORE_QUERYABLE.search(line):
                        self.add("WARN", "SRC", path, number,
                                 "IQueryable in Core.Application; query composition belongs in a repository method "
                                 "(Infrastructure.Persistence)")

    def check_use_cases(self) -> None:
        application = self.project_dir("Core.Application")
        if application is None:
            return

        registrations = set()
        for path in self.files(application):
            registrations.update(re.findall(r"Add(?:Transient|Scoped|Singleton)<\s*(\w+)\.Handler\s*>", self.read(path)))

        interactors = application / "Interactors"
        for path in self.files(interactors):
            text = self.read(path)
            if not re.search(r"\bclass\s+Handler\b", text):
                continue

            lines = text.splitlines()
            outer = re.search(r"\bclass\s+(\w+)", text)
            use_case = outer.group(1) if outer else path.stem
            line_of = lambda pattern: next((i for i, l in enumerate(lines, 1) if re.search(pattern, l)), None)

            if use_case not in registrations:
                self.add("ERROR", "UC", path, line_of(r"\bclass\s+Handler\b"),
                         f"{use_case}.Handler is not registered in AddHandlers() - it compiles and fails at runtime")

            locator = line_of(r"\bIServiceProvider\b|\bGetRequiredService\s*<|\bGetService\s*<")
            if locator:
                self.add("ERROR", "UC", path, locator,
                         f"{use_case} resolves services by hand; handlers take ports through the primary constructor")

            if "Queries" in path.relative_to(interactors).parts:
                write = line_of(r"\.(CreateAsync|UpdateAsync|DeleteAsync|SaveChangesAsync|SaveChanges)\s*\(")
                if write:
                    self.add("WARN", "UC", path, write, f"{use_case} is a query but appears to write")

    def check_ports(self) -> None:
        application = self.project_dir("Core.Application")
        if application is None:
            return

        outside_core = ""
        for layer in ("Infrastructure", "Presentation"):
            for name in self.projects_of(layer):
                for path in self.files(self.project_dir(name)):
                    outside_core += self.read(path) + "\n"

        for kind, severity in (("Repositories", "ERROR"), ("Services", "WARN")):
            for path in self.files(application / "Interfaces" / kind):
                for interface in re.findall(r"\binterface\s+(I\w+)", self.read(path)):
                    registered = re.search(
                        rf"<\s*{interface}\s*[,>]|typeof\(\s*{interface}\s*\)", outside_core)
                    if not registered:
                        self.add(severity, "PORT", path, None,
                                 f"{interface} has no registered implementation in Infrastructure / Presentation")

    def check_infrastructure_visibility(self) -> None:
        declaration = re.compile(r"^\s*public\s+(?!static\b)(?:(?:sealed|abstract|partial)\s+)*(class|record|struct)\s+(\w+)")
        for name in self.projects_of("Infrastructure"):
            for path in self.files(self.project_dir(name)):
                if path.name == "DependencyInjection.cs":
                    continue
                for number, line in enumerate(self.read(path).splitlines(), 1):
                    match = declaration.match(line)
                    if match and not line.startswith(("        ", "\t\t")):  # ignore nested types
                        self.add("WARN", "VIS", path, number,
                                 f"{match.group(2)} is public; Infrastructure types are internal "
                                 "(only DependencyInjection is public)")

    def check_hosts(self) -> None:
        layer_methods: dict[str, str] = {}  # method -> project
        method = re.compile(r"public\s+static\s+\w+\s+(Add\w+)\s*\(")

        for name in self.projects_of("Infrastructure"):
            di = self.project_dir(name) / "DependencyInjection.cs"
            if not di.is_file():
                self.add("WARN", "HOST", self.projects[name], None, f"{name} has no DependencyInjection.cs")
                continue
            current = None
            for number, line in enumerate(self.read(di).splitlines(), 1):
                match = method.search(line)
                if match:
                    current = match.group(1)
                    if current.endswith("Layer"):
                        layer_methods[current] = name
                if current and current.endswith("Layer") and "AddHostedService<" in line:
                    self.add("ERROR", "HOST", di, number,
                             f"background loop registered inside {current}: every host that composes the layer "
                             "would run it. Move it to an opt-in method (e.g. AddMessagingConsumers) called by one host")

        application_method = None
        application = self.project_dir("Core.Application")
        if application and (application / "DependencyInjection.cs").is_file():
            for match in method.finditer(self.read(application / "DependencyInjection.cs")):
                if match.group(1).endswith("Layer"):
                    application_method = match.group(1)

        for name in self.projects_of("Presentation"):
            host_dir = self.project_dir(name)
            program = host_dir / "Program.cs"
            if not program.is_file():
                continue
            composition = "\n".join(self.read(path) for path in self.files(host_dir)
                                    if path.name in ("Program.cs", "DependencyInjection.cs"))

            by_hand = re.search(r"Add(?:Transient|Scoped)<\s*\w+\.Handler\s*>", composition)
            if by_hand:
                self.add("WARN", "HOST", program, None,
                         f"{name} registers handlers one by one; compose the layers instead "
                         f"({application_method or 'AddApplicationLayer'} + Infrastructure layers)")

            composes_application = application_method and re.search(rf"\.{application_method}\s*\(", composition)
            if composes_application:
                for layer_method, project in sorted(layer_methods.items()):
                    if not re.search(rf"\.{layer_method}\s*\(", composition):
                        self.add("WARN", "HOST", program, None,
                                 f"{name} composes the Application layer but not {layer_method} ({project}); "
                                 "if any handler uses that layer's ports the host fails DI validation at startup")
            elif not by_hand:
                self.add("WARN", "HOST", program, None,
                         f"{name} does not compose the Application layer yet (no use cases reachable from this host)")

    # ------------------------------------------------------------------ run

    def run(self) -> None:
        self.check_references()
        self.check_core_sources()
        self.check_use_cases()
        self.check_ports()
        self.check_infrastructure_visibility()
        self.check_hosts()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=".", help="solution folder (default: current directory)")
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    checker = Checker(root)
    if not checker.discover():
        print(f"No Core.* projects found under {root} - is this a CleanSolution-style solution?", file=sys.stderr)
        return 2

    checker.run()

    errors = [f for f in checker.findings if f.severity == "ERROR"]
    warnings = [f for f in checker.findings if f.severity == "WARN"]

    print(f"Projects: {', '.join(sorted(checker.projects))}")
    for title, group in (("Errors", errors), ("Warnings", warnings)):
        if group:
            print(f"\n{title} ({len(group)})")
            for finding in sorted(group, key=lambda f: (f.rule, f.location)):
                print(f"  [{finding.rule}] {finding.location} - {finding.message}")

    print(f"\n{len(errors)} error(s), {len(warnings)} warning(s).")
    return 1 if errors or (args.strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
