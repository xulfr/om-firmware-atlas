# Unconfirmed notes on card updates

These come from chat messages, not from tests the Atlas has confirmed. Use them as leads, and follow your project's own guide. For plain advice, read [Before you install](before-you-install.md).

Owners and developers on the [Caduceus Discord](../views/sources/caduceus-discord.md) reported several practical details during November 2026 (unverified against official service documentation; check your exact model's guide first):

- **Check the file on the card itself (`[observed]`, OM-3).** Deterministic patchers such as Caduceus for OM-3 check your official file and compare the finished `E1479999.BIN` against the release `SHA256SUMS` before saving, but copying to the card is a separate step — verify the checksum of the file **on the SD card** when possible.
- **Watch out for faulty card readers (`[observed]`, OM-5 Mark II).** One owner's faulty SD card reader corrupted a stock firmware file: the update failed and the red indicator stayed solid for roughly 10 minutes before recovery succeeded with a clean copy.
- **Immediate blink vs writing flash (`[observed / inference]`, E-P7 / OM-3).** The camera checks the update file's built-in checksum before writing flash and skips the update on a mismatch; an immediate blink with no steady LED phase was described as a rejected file with flash untouched.
- **Power switch vs battery during an update (`[observed]`, E-P7).** On tested bodies the power switch is ignored while an update is running; **removing the battery** is what interrupts a write and risks leaving the camera unable to start.
- **Updates take longer than 2 minutes (`[observed]`, OM-3).** Card updates routinely take longer than the 2 minutes stated on screen, even with official OM firmware — wait for the completion prompt or indicator rather than timing 2 minutes.
