{ pkgs ? import <nixpkgs> {} }:

let
  ifLinux = pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux;

in pkgs.mkShell {
  nativeBuildInputs = [
    # Mirrors pyproject.toml (this shell uses nixpkgs' Python packages
    # rather than uv)
    (pkgs.python3.withPackages (pp: with pp; [
      # Firmware build
      adafruit-nrfutil
      cbor
      click
      cryptography
      intelhex

      # Simulator and tests
      numpy
      pillow
      pysdl2

      pytest

      # Docs
      sphinx

      # wasptool (tools/wasptool): run it as python -m wasptool with
      # PYTHONPATH=tools/wasptool/src
      bleak
    ]))
    # The toolchain the firmware is tested with (Debian ships 14.2 too);
    # on a nixpkgs without it, whatever version nixpkgs has
    (pkgs.gcc-arm-embedded-14 or pkgs.gcc-arm-embedded)
    pkgs.graphviz
  ] ++ ifLinux [
    pkgs.bluez
  ];
}
