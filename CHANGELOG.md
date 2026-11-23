# Changelog

## Unreleased

- Values, changes and tooltips print through the shared number formatter; under display units, in-chart currency drops trailing zeros ("$12.5K") while tooltips and screen-reader labels keep two decimals ("$12.50K").
- An unrecognised per-row Format value (for example "bogus") falls back to the global Value Format, as the user guide states, instead of printing a plain number; letter case and surrounding spaces no longer matter ("Currency " is currency).
