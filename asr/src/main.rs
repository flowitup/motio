//! `motio-asr`: Motio's listening step, a small command around the tinyasr library (github.com/dkaraush/tinyasr).
//!
//! The engine (motio/asr.py) runs it as a separate program, so a stuck run can be killed and a crash never takes the
//! engine down. Audio in: a 16 kHz mono 16-bit wav (what asr._wav writes with FFmpeg). Model files: uncompressed
//! (asr.py downloads the .gz files and unpacks them).
//!
//!     motio-asr version
//!     motio-asr detect --lid tinylid.bin --vad silero_vad.onnx --candidates zh,en,fr audio.wav
//!         -> {"language":"zh","p":0.98}            ({"language":null} when nothing is said)
//!     motio-asr transcribe --model zh.tzf --vad silero_vad.onnx --lang zh [--beam 4] [--threads 4] audio.wav
//!         -> one line per piece: {"words":[["你",0.52,0.70,true],...]}  (text, start s, end s, written without space)
//!         stderr: "progress 0.42" lines
//!
//! Errors: a message on stderr and exit code 1 (2 for wrong arguments).

use std::io::Write;
use std::process::ExitCode;

const USAGE: &str = "usage:\n  motio-asr version\n  motio-asr detect --lid FILE --vad FILE --candidates a,b,c AUDIO.wav\n  \
motio-asr transcribe --model FILE --vad FILE --lang CODE [--beam N] [--threads N] AUDIO.wav";

/// How much audio language identification hears: tinylid takes the first 30 s of speech, so 3 minutes from the start
/// leave room for a silent or musical opening.
const DETECT_SECONDS: usize = 180;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let Some(cmd) = args.first() else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    let opts = match Opts::parse(&args[1..]) {
        Ok(o) => o,
        Err(e) => {
            eprintln!("{e}\n{USAGE}");
            return ExitCode::from(2);
        }
    };
    let r = match cmd.as_str() {
        "version" => {
            println!("{{\"tinyasr\":{},\"cli\":\"{}\"}}", tinyasr::version(), env!("CARGO_PKG_VERSION"));
            Ok(())
        }
        "detect" => detect(&opts),
        "transcribe" => transcribe(&opts),
        _ => {
            eprintln!("unknown command {cmd}\n{USAGE}");
            return ExitCode::from(2);
        }
    };
    match r {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{e}");
            ExitCode::from(1)
        }
    }
}

#[derive(Default)]
struct Opts {
    model: Option<String>,
    vad: Option<String>,
    lid: Option<String>,
    lang: Option<String>,
    candidates: Option<String>,
    beam: Option<usize>,
    threads: Option<usize>,
    audio: Option<String>,
}

impl Opts {
    fn parse(args: &[String]) -> Result<Opts, String> {
        let mut o = Opts::default();
        let mut it = args.iter();
        while let Some(a) = it.next() {
            let mut value = || it.next().cloned().ok_or(format!("{a} needs a value"));
            match a.as_str() {
                "--model" => o.model = Some(value()?),
                "--vad" => o.vad = Some(value()?),
                "--lid" => o.lid = Some(value()?),
                "--lang" => o.lang = Some(value()?),
                "--candidates" => o.candidates = Some(value()?),
                "--beam" => o.beam = Some(value()?.parse().map_err(|_| "--beam takes a number")?),
                "--threads" => o.threads = Some(value()?.parse().map_err(|_| "--threads takes a number")?),
                _ if a.starts_with("--") => return Err(format!("unknown option {a}")),
                _ if o.audio.is_none() => o.audio = Some(a.clone()),
                _ => return Err(format!("unexpected argument {a}")),
            }
        }
        Ok(o)
    }

    fn need<'a>(v: &'a Option<String>, name: &str) -> Result<&'a str, String> {
        v.as_deref().ok_or(format!("--{name} is missing"))
    }

    fn threads(&self) -> usize {
        self.threads
            .unwrap_or_else(|| std::thread::available_parallelism().map_or(1, |n| n.get()).min(8))
            .max(1)
    }
}

fn detect(o: &Opts) -> Result<(), String> {
    let audio = read_wav(Opts::need(&o.audio, "audio")?, Some(DETECT_SECONDS * tinyasr::SAMPLE_RATE as usize))?;
    let mut lid = tinyasr::lid::Model::from_file(Opts::need(&o.lid, "lid")?).map_err(|e| format!("tinylid: {e}"))?;
    let vad = std::fs::read(Opts::need(&o.vad, "vad")?).map_err(|e| format!("vad file: {e}"))?;
    lid.set_vad(&vad).map_err(|e| format!("vad: {e}"))?;
    lid.set_threads(o.threads());
    let candidates: Vec<&str> = Opts::need(&o.candidates, "candidates")?.split(',').map(str::trim).filter(|c| !c.is_empty()).collect();
    match lid.detect(&audio, &candidates) {
        Some((lang, p)) => println!("{{\"language\":{},\"p\":{}}}", json_str(&lang), num(p)),
        None => println!("{{\"language\":null}}"),
    }
    Ok(())
}

fn transcribe(o: &Opts) -> Result<(), String> {
    let audio = read_wav(Opts::need(&o.audio, "audio")?, None)?;
    let mut models = tinyasr::Models::load_file(Opts::need(&o.model, "model")?, Opts::need(&o.vad, "vad")?)
        .map_err(|e| format!("model: {e}"))?;
    models.set_threads(o.threads());
    let mut t = tinyasr::Transcription::new(&models, Opts::need(&o.lang, "lang")?, o.beam.unwrap_or(tinyasr::DEFAULT_BEAM))?;
    let total = (audio.len() as f32 / tinyasr::SAMPLE_RATE as f32).max(0.001);
    let out = std::io::stdout();
    let mut out = out.lock();
    let mut shown = -1i32;
    let mut emit = |words: Vec<tinyasr::Word>, out: &mut std::io::StdoutLock, pos: f32| -> Result<(), String> {
        if !words.is_empty() {
            let items: Vec<String> = words
                .iter()
                .map(|w| format!("[{},{},{},{}]", json_str(&w.text), num(w.start), num(w.end), w.join))
                .collect();
            writeln!(out, "{{\"words\":[{}]}}", items.join(",")).map_err(|e| e.to_string())?;
            out.flush().map_err(|e| e.to_string())?;
        }
        let pct = ((pos / total).clamp(0.0, 1.0) * 100.0) as i32;
        if pct != shown {
            shown = pct;
            eprintln!("progress {:.2}", pct as f32 / 100.0);
        }
        Ok(())
    };
    // ten seconds at a time, taking pieces out as they are ready: the library keeps only a small window of audio
    for chunk in audio.chunks(10 * tinyasr::SAMPLE_RATE as usize) {
        t.push(chunk);
        while let Some(words) = t.next() {
            let pos = t.position();
            emit(words, &mut out, pos)?;
        }
    }
    t.finish();
    while let Some(words) = t.next() {
        let pos = t.position();
        emit(words, &mut out, pos)?;
    }
    eprintln!("progress 1.00");
    Ok(())
}

/// The samples of a 16 kHz mono 16-bit PCM wav as floats in [-1, 1], at most `limit` of them.
fn read_wav(path: &str, limit: Option<usize>) -> Result<Vec<f32>, String> {
    let buf = std::fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    if buf.len() < 12 || &buf[0..4] != b"RIFF" || &buf[8..12] != b"WAVE" {
        return Err(format!("{path}: not a wav file"));
    }
    let u16_at = |i: usize| u16::from_le_bytes([buf[i], buf[i + 1]]);
    let u32_at = |i: usize| u32::from_le_bytes([buf[i], buf[i + 1], buf[i + 2], buf[i + 3]]);
    let mut pos = 12;
    let mut format_ok = false;
    while pos + 8 <= buf.len() {
        let id = &buf[pos..pos + 4];
        let size = u32_at(pos + 4) as usize;
        let body = pos + 8;
        if id == b"fmt " && body + 16 <= buf.len() {
            let (kind, channels, rate, bits) = (u16_at(body), u16_at(body + 2), u32_at(body + 4), u16_at(body + 14));
            if !(kind == 1 || kind == 0xFFFE) || channels != 1 || rate != tinyasr::SAMPLE_RATE || bits != 16 {
                return Err(format!(
                    "{path}: needs 16 kHz mono 16-bit PCM, has {rate} Hz, {channels} channel(s), {bits} bit (format {kind})"
                ));
            }
            format_ok = true;
        } else if id == b"data" {
            if !format_ok {
                return Err(format!("{path}: no format chunk before the samples"));
            }
            // FFmpeg writing to a pipe leaves the size at 0 or 0xFFFFFFFF: then the samples run to the end of the file
            let end = if size == 0 || size == u32::MAX as usize { buf.len() } else { (body + size).min(buf.len()) };
            let mut n = (end - body) / 2;
            if let Some(limit) = limit {
                n = n.min(limit);
            }
            return Ok((0..n).map(|i| i16::from_le_bytes([buf[body + 2 * i], buf[body + 2 * i + 1]]) as f32 / 32768.0).collect());
        }
        pos = body + size + (size & 1);
    }
    Err(format!("{path}: no samples in the wav file"))
}

fn num(x: f32) -> String {
    if x.is_finite() { format!("{:.3}", x) } else { "0".to_string() }
}

fn json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strings_are_json() {
        assert_eq!(json_str("a\"b\\c\nd\u{1}"), "\"a\\\"b\\\\c\\nd\\u0001\"");
        assert_eq!(json_str("你好"), "\"你好\"");
    }

    #[test]
    fn options() {
        let args: Vec<String> = ["--model", "m.tzf", "--beam", "2", "a.wav"].iter().map(|s| s.to_string()).collect();
        let o = Opts::parse(&args).unwrap();
        assert_eq!(o.model.as_deref(), Some("m.tzf"));
        assert_eq!(o.beam, Some(2));
        assert_eq!(o.audio.as_deref(), Some("a.wav"));
        assert!(Opts::parse(&["--beam".to_string()]).is_err());
        assert!(Opts::parse(&["--nope".to_string()]).is_err());
    }

    #[test]
    fn wav_samples() {
        let dir = std::env::temp_dir().join(format!("motio-asr-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let samples: [i16; 4] = [0, 16384, -32768, 32767];
        let mut w = Vec::new();
        w.extend_from_slice(b"RIFF");
        w.extend_from_slice(&(36u32 + 8).to_le_bytes());
        w.extend_from_slice(b"WAVEfmt ");
        w.extend_from_slice(&16u32.to_le_bytes());
        for v in [1u16, 1] {
            w.extend_from_slice(&v.to_le_bytes());
        }
        w.extend_from_slice(&16000u32.to_le_bytes());
        w.extend_from_slice(&32000u32.to_le_bytes());
        for v in [2u16, 16] {
            w.extend_from_slice(&v.to_le_bytes());
        }
        w.extend_from_slice(b"data");
        w.extend_from_slice(&8u32.to_le_bytes());
        for s in samples {
            w.extend_from_slice(&s.to_le_bytes());
        }
        let p = dir.join("a.wav");
        std::fs::write(&p, &w).unwrap();
        let got = read_wav(p.to_str().unwrap(), None).unwrap();
        assert_eq!(got, vec![0.0, 0.5, -1.0, 32767.0 / 32768.0]);
        assert_eq!(read_wav(p.to_str().unwrap(), Some(2)).unwrap().len(), 2);
        std::fs::write(&p, b"RIFFxxxxWAVE").unwrap();
        assert!(read_wav(p.to_str().unwrap(), None).is_err());
        std::fs::remove_dir_all(&dir).ok();
    }
}
