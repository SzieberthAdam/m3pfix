# The DAC filter setting

The M3 Pro's DAC is the ESS ES9218P.
Its filter setting (Settings → Play settings → Lowpass filter mode) picks the chip's digital interpolation filter, the 8× oversampling filter every PCM file goes through before the conversion.
It cannot be switched off: the chip's only bypass expects audio already oversampled 8× by the player, which the M3 Pro's player does not do, so the setting chooses between eight filters, all of them low-pass.

## What each mode is

The player writes the row's index (the first row is 0) unchanged into the chip's register 7, bits [7:5]; the names below are the datasheet's (ES9218P datasheet v2.0, register 7 on page 43, figures on pages 23–24).
The frequencies are for 44.1 kHz files; for other sample rates scale them by rate ÷ 44.1 kHz.

| Row | Value | Filter | Flat to (kHz) | −3 dB at (kHz) | Stop band |
| --- | --- | --- | --- | --- | --- |
| 1 | 000 | Linear phase, fast roll-off | 20.0 | 21.3 | below −120 dB from 24.3 kHz |
| 2 | 001 | Linear phase, slow roll-off | 15.7 | 19.8 | below −82 dB from 28.2 kHz |
| 3 | 010 | Minimum phase, fast roll-off | 20.0 | 21.7 | below −100 dB from 24.1 kHz |
| 4 | 011 | Minimum phase, slow roll-off | 16.0 | 19.2 | below −97 dB from 28.0 kHz |
| 5 | 100 | Apodizing fast roll-off, type 1 (factory setting) | 18.0 | 20.3 | below −80 dB at 22.05 kHz, −100 dB further up |
| 6 | 101 | Apodizing fast roll-off, type 2 | 18.0 | 20.3 | below −81 dB at 22.05 kHz, −97 dB further up |
| 7 | 110 | Hybrid fast roll-off | 17.8 | 19.0 | below −94.5 dB from 22.2 kHz |
| 8 | 111 | Brick wall | 19.2 | 19.9 | below −100 dB from 22.05 kHz |

"Flat to" is the pass band (within 0.002 to 0.1 dB, depending on the filter).

## How they differ

- Fast roll-off filters keep the treble flat almost to 20 kHz and remove the images above it well; slow roll-off ones start to cut earlier (from about 16 kHz) and let more of the images through, with a shorter impulse response.
- Linear phase filters ring before and after a transient (symmetric impulse response); minimum phase ones ring only after it and have a shorter delay.
- The apodizing filters cut at half the sample rate (22.05 kHz for CD audio), which also removes the ringing an earlier filter left in the recording; type 2 has a shorter delay than type 1.
- The brick wall filter has the steepest cut and the longest ringing.

Whether any of this is audible depends on the listener; the differences lie at the top of the audio band or above it, and are largest with 44.1 kHz files.

## Notes

- The eight filters are the chip's PCM filters; DSD files take the chip's DSD path.
- The player sends the stored mode to the chip at start and again when playback starts.
- Details of the code and the chip are in [`research/investigations/F6.md`](../research/investigations/F6.md).
