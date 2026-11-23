# Changelog

## Unreleased

- A title stays on its one line while the title and one row fit, and the rows scroll under it; the title gives way only when the title and one row cannot both fit (Desktop build a8eacee dropped the Arrow title on a 300x200 card).
- Dumbbell, Tapered and Arrow on a small card: the names narrow and the value labels give way before the card says "Enlarge to see N rows", so the rows draw and scroll; the message is left for a card where one row cannot fit; content padding gives way before the names or the value labels do (Desktop build a8eacee showed "Enlarge to see 7 rows" for the 7-row sample on a 300x200 Dumbbell).
- Values, changes and tooltips print through the shared number formatter; under display units, in-chart currency drops trailing zeros ("$12.5K") while tooltips and screen-reader labels keep two decimals ("$12.50K").
- An unrecognised per-row Format value (for example "bogus") falls back to the global Value Format, as the user guide states, instead of printing a plain number; letter case and surrounding spaces no longer matter ("Currency " is currency).
- A value or change that rounds to zero prints "0.0" instead of "-0.0" (for example -0.001 at one decimal), in the chart, tooltips and screen-reader labels.
- A value, change or currency amount of 1e21 or more (after display units) prints in exponent form ("1.0E+308", "$1.00E+308") instead of every digit, so a very large row still draws.
- A change that prints as zero carries no sign and no up/down arrow ("0.0% $0K", not "+0.0% +$0K"), in the chart, tooltips and screen-reader labels.
- A change that prints as zero also draws its change pill and change text in the neutral colour, as an unchanged row does, whatever its unrounded direction (a rise of $0.2 at thousands reads "0.0% $0K" in grey, not green); the Now and Then marks keep their direction colour.
- Arrow comet style: on a light card (a light report, or a forced Light mode) the change pill's text is checked against the tinted pill actually drawn, so a decrease that measured 4.36:1 on its pill now prints in black (the pill keeps its colour).
- A card too small for its rows is never blank: every row stays at its full size and the rows scroll; as in Power BI's own table, the last row in view can be cut by the bottom edge, the cue that more rows are below (the title drops to one line first on a very small card); only when not one row fits does the card say "Enlarge to see N rows". Rows are no longer shrunk to fit.
- Every style (Tapered, Arrow, Trail and the dumbbell) prints the same "Enlarge to see N rows" when its body cannot draw at the card's size, in place of "Not enough space".
- The hidden title (the accessible name screen readers announce) of a card that cannot draw its rows says "Enlarge to see N rows", the same words as the visible message, in place of "Not enough space to show comparison".
- "Enlarge to see N rows" looks the same at every card size and in every style: centred in the card in the theme's text colour, with the title on one line (a 200x120 card printed it small and grey at the top).
- Arrow comet style: a card too narrow for the Now value column next to the change pill (300 px wide for the six-row sample) drops that column and draws its rows, the change pill kept and the Now value still in each row's tooltip, instead of saying "Enlarge to see N rows".
