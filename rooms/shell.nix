{ pkgs ? import <nixpkgs> {} }:

pkgs.mkShell {
  name = "ito_rooms";
  buildInputs = [
    pkgs.go
    pkgs.gcc
    pkgs.gopls
    pkgs.websocat
  ];
}