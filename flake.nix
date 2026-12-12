{
  description = "MCP server that finds MIT OpenCourseWare problem sets and exams by topic";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      py = pkgs.python3Packages;

      ocw-mcp = py.buildPythonApplication {
        pname = "ocw-mcp";
        version = "0.1.0";
        pyproject = true;
        src = pkgs.lib.fileset.toSource {
          root = ./.;
          fileset = pkgs.lib.fileset.unions [
            ./pyproject.toml
            ./README.md
            ./src
            ./tests
          ];
        };

        build-system = [ py.hatchling ];
        dependencies = [
          py.mcp
          py.httpx
          py.pydantic
        ];

        nativeCheckInputs = [
          py.pytestCheckHook
          py.pytest-asyncio
          pkgs.poppler-utils
        ];

        # pdftotext / pdftoppm / pdfinfo are called as subprocesses
        makeWrapperArgs = [
          "--prefix"
          "PATH"
          ":"
          (pkgs.lib.makeBinPath [ pkgs.poppler-utils ])
        ];

        meta.mainProgram = "ocw-mcp";
      };
    in
    {
      packages.${system}.default = ocw-mcp;
      checks.${system}.default = ocw-mcp;

      devShells.${system}.default = pkgs.mkShell {
        packages = [
          pkgs.uv
          pkgs.poppler-utils
        ];
      };
    };
}
