# Changelog

## Unreleased

- Values, changes and tooltips print through the shared number formatter; under display units, in-chart currency drops trailing zeros ("$12.5K") while tooltips and screen-reader labels keep two decimals ("$12.50K").
- An unrecognised per-row Format value (for example "bogus") falls back to the global Value Format, as the user guide states, instead of printing a plain number; letter case and surrounding spaces no longer matter ("Currency " is currency).
- A value or change that rounds to zero prints "0.0" instead of "-0.0" (for example -0.001 at one decimal), in the chart, tooltips and screen-reader labels.
- A value, change or currency amount of 1e21 or more (after display units) prints in exponent form ("1.0E+308", "$1.00E+308") instead of every digit, so a very large row still draws.
- A change that prints as zero carries no sign and no up/down arrow ("0.0% $0K", not "+0.0% +$0K"), in the chart, tooltips and screen-reader labels.
- A change that prints as zero also draws its change pill and change text in the neutral colour, as an unchanged row does, whatever its unrounded direction (a rise of $0.2 at thousands reads "0.0% $0K" in grey, not green); the Now and Then marks keep their direction colour.
- Arrow comet style: on a light card (a light report, or a forced Light mode) the change pill's text is checked against the tinted pill actually drawn, so a decrease that measured 4.36:1 on its pill now prints in black (the pill keeps its colour).
- A card too small for its rows is never blank: it draws as many whole rows as fit with an "N more" line (the title drops to one line first), or says "Enlarge to see N rows" when not one row fits; rows are no longer shrunk or left half drawn on a card that cannot hold two rows. A card that holds two rows or more scrolls as before.
