# Riffkit Phase 2: Band Practice Prep (partly started)

**Status:** Tempo, chords and sections have started: Owen unparked those three on 2026-12-25 (tempo: [#57](https://github.com/owencorpening/riffkit/issues/57)). The rest hasn't, and stays parked until Ghost Tracker has its first paying customer.
**Owner:** Owen. **Test group:** my church band (keys, bass, guitar, drums, lead vocal).

## The problem
Sunday afternoon, the band leader picks 4 songs for Tuesday rehearsal (Wednesday service). Each member needs to learn their part from a recording in about 2 days. Existing tools (Planning Center Music Stand, OnSong) distribute charts someone already wrote. They don't start from audio.

## The angle
**Recording in, rehearsal-ready material out.** Riffkit listens to the song and produces what each player needs to practice.

## Scope (MVP)
1. **Song analysis:** key, tempo, sections (verse/chorus/bridge), chord changes.
2. **Transpose:** one tap to move to the singer's key.
3. **Practice tools:** loop a section, slow down without changing pitch.
4. **Bring-your-own lyrics:** the church pastes lyrics it is already licensed for (CCLI). Riffkit aligns them to sections. Riffkit never supplies lyrics.
5. **Share the set:** leader sends the 4-song set; each member opens it on their own device.

## Later (not MVP)
- Stem separation, so each player can isolate or mute their instrument.
- CCLI usage logging, to make the church's required reporting easier.
- Per-instrument views (bass sees root notes, drums see sections and tempo).

## Guardrails
- Chords, keys and structure only from audio. Lyrics come only from the church's own licensed copy.
- Not legal advice: confirm CCLI terms before any public release.
- No new features until the MVP is used by my band for 4 straight weeks.

## Assumptions to test (before building much)
- [ ] Most target churches already hold a CCLI license.
- [ ] My band leader would use this instead of, or alongside, what they use now.
- [ ] Band members find the chord and section output accurate enough to practice from.
- [ ] Someone would pay for it (ask 3 band leaders outside my church).

## Definition of done (Phase 2)
My band prepares one full Tuesday rehearsal entirely from Riffkit output, and at least one other church band tries it.

## Steps when unparked
1. Ask my band leader what they use today and what's painful about it.
2. Run Riffkit on one past set; check key, tempo, sections and chords by ear.
3. Build transpose + loop/slow on top of the analysis.
4. Add bring-your-own lyrics alignment.
5. Pilot with my band for 4 weeks; fix what they hit.
6. Show it to 3 outside band leaders.
