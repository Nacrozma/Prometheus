//! The wake word "ATLAS": a streaming keyword spotter fed 16 kHz mono audio in short blocks.
//!
//! * `SherpaKws`: the sherpa-onnx keyword spotter (zipformer, gigaspeech, int8), called through the
//!   sherpa-onnx C API. The library is loaded at run time from the sherpa-onnx engine Atlas already
//!   installed and verified for speech output (the "shared" build ships `lib/` with the C API and
//!   ONNX Runtime); nothing is bundled with Atlas. Audio is decoded in memory and dropped.
//! * `FixtureKws`: a deterministic stand-in for automated tests. It "hears" the keyword when an
//!   880 Hz test tone dominates the signal for 300 ms, which no speech does. Test builds only.
//!
//! Sensitivity presets come from a synthetic evaluation (`scripts/wake_eval.py`, results in
//! `docs/presence/wake_eval_2026-12-29.json`): Piper voices, near-miss decoys and ordinary speech.
//! Real voices, rooms and microphones differ; the diagnostics count what happens in use.

use crate::error::{AtlasError, Result};
use crate::voice::download::find_file;
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

pub const SAMPLE_RATE: u32 = 16_000;
/// The keyword as the model's BPE tokens (sentencepiece, the model's own `bpe.model`), and its name.
pub const KEYWORD_TOKENS: &str = "▁AT LA S";
pub const KEYWORD: &str = "ATLAS";
/// Model files inside the downloaded archive.
pub const MODEL_FILES: [&str; 4] = [
    "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
    "decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
    "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
    "tokens.txt",
];

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default, Hash)]
#[serde(rename_all = "snake_case")]
pub enum Sensitivity {
    /// Fewest false wakes; misses more.
    Low,
    #[default]
    Balanced,
    /// Wakes most readily; more false wakes on similar words ("at last").
    High,
}

impl Sensitivity {
    /// (keywords_threshold, keywords_score). Lower threshold and higher score trigger more easily.
    pub fn params(self) -> (f32, f32) {
        match self {
            Sensitivity::Low => (0.10, 1.0),
            Sensitivity::Balanced => (0.10, 1.25),
            Sensitivity::High => (0.05, 1.5),
        }
    }
}

pub trait KeywordSpotter: Send {
    fn name(&self) -> &'static str;
    /// Feed 16 kHz mono samples in [-1, 1]. True when the keyword ended within this block.
    fn accept(&mut self, samples: &[f32]) -> bool;
    /// Forget everything heard so far.
    fn reset(&mut self);
}

// ---------------------------------------------------------------------------------------------
// sherpa-onnx C API (v1.12.40, sherpa-onnx/c-api/c-api.h). Layouts must match the header exactly.

mod ffi {
    use std::os::raw::{c_char, c_float};

    #[repr(C)]
    pub struct FeatureConfig {
        pub sample_rate: i32,
        pub feature_dim: i32,
    }
    #[repr(C)]
    pub struct OnlineTransducerModelConfig {
        pub encoder: *const c_char,
        pub decoder: *const c_char,
        pub joiner: *const c_char,
    }
    #[repr(C)]
    pub struct OnlineParaformerModelConfig {
        pub encoder: *const c_char,
        pub decoder: *const c_char,
    }
    #[repr(C)]
    pub struct OneModel {
        pub model: *const c_char,
    }
    #[repr(C)]
    pub struct OnlineModelConfig {
        pub transducer: OnlineTransducerModelConfig,
        pub paraformer: OnlineParaformerModelConfig,
        pub zipformer2_ctc: OneModel,
        pub tokens: *const c_char,
        pub num_threads: i32,
        pub provider: *const c_char,
        pub debug: i32,
        pub model_type: *const c_char,
        pub modeling_unit: *const c_char,
        pub bpe_vocab: *const c_char,
        pub tokens_buf: *const c_char,
        pub tokens_buf_size: i32,
        pub nemo_ctc: OneModel,
        pub t_one_ctc: OneModel,
    }
    #[repr(C)]
    pub struct KeywordSpotterConfig {
        pub feat_config: FeatureConfig,
        pub model_config: OnlineModelConfig,
        pub max_active_paths: i32,
        pub num_trailing_blanks: i32,
        pub keywords_score: c_float,
        pub keywords_threshold: c_float,
        pub keywords_file: *const c_char,
        pub keywords_buf: *const c_char,
        pub keywords_buf_size: i32,
    }
    #[repr(C)]
    pub struct KeywordResult {
        pub keyword: *const c_char,
        pub tokens: *const c_char,
        pub tokens_arr: *const *const c_char,
        pub count: i32,
        pub timestamps: *mut c_float,
        pub start_time: c_float,
        pub json: *const c_char,
    }
    pub enum Spotter {}
    pub enum Stream {}

    pub type Create = unsafe extern "C" fn(*const KeywordSpotterConfig) -> *const Spotter;
    pub type DestroySpotter = unsafe extern "C" fn(*const Spotter);
    pub type CreateStream = unsafe extern "C" fn(*const Spotter) -> *const Stream;
    pub type DestroyStream = unsafe extern "C" fn(*const Stream);
    pub type AcceptWaveform = unsafe extern "C" fn(*const Stream, i32, *const c_float, i32);
    pub type IsReady = unsafe extern "C" fn(*const Spotter, *const Stream) -> i32;
    pub type Decode = unsafe extern "C" fn(*const Spotter, *const Stream);
    pub type Reset = unsafe extern "C" fn(*const Spotter, *const Stream);
    pub type GetResult = unsafe extern "C" fn(*const Spotter, *const Stream) -> *const KeywordResult;
    pub type DestroyResult = unsafe extern "C" fn(*const KeywordResult);
}

/// The library file names inside the engine folder.
fn lib_names() -> (&'static str, &'static str) {
    if cfg!(windows) {
        ("onnxruntime.dll", "sherpa-onnx-c-api.dll")
    } else if cfg!(target_os = "macos") {
        ("libonnxruntime.dylib", "libsherpa-onnx-c-api.dylib")
    } else {
        ("libonnxruntime.so", "libsherpa-onnx-c-api.so")
    }
}

/// Where the engine's C API and ONNX Runtime are, if this engine folder has them.
pub fn find_libraries(engine_dir: &Path) -> Option<(PathBuf, PathBuf)> {
    let (ort, capi) = lib_names();
    let capi = find_file(engine_dir, capi)?;
    // Prefer the ONNX Runtime next to the C API (Windows archives also have a copy in bin/).
    let ort = capi.parent().map(|d| d.join(ort)).filter(|p| p.is_file()).or_else(|| find_file(engine_dir, ort))?;
    Some((ort, capi))
}

#[cfg(windows)]
unsafe fn open(path: &Path) -> std::result::Result<libloading::Library, libloading::Error> {
    // Resolve the library's own dependencies from its folder first (LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR |
    // LOAD_LIBRARY_SEARCH_DEFAULT_DIRS), never from the current directory.
    use libloading::os::windows::{Library, LOAD_LIBRARY_SEARCH_DEFAULT_DIRS, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR};
    unsafe { Library::load_with_flags(path, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS).map(Into::into) }
}

#[cfg(not(windows))]
unsafe fn open(path: &Path) -> std::result::Result<libloading::Library, libloading::Error> {
    // RTLD_NOW | RTLD_GLOBAL: ONNX Runtime, loaded first, then satisfies the C API's dependency.
    unsafe { libloading::os::unix::Library::open(Some(path), libc_flags()).map(Into::into) }
}

#[cfg(not(windows))]
fn libc_flags() -> i32 {
    libloading::os::unix::RTLD_NOW | libloading::os::unix::RTLD_GLOBAL
}

pub struct SherpaKws {
    spotter: *const ffi::Spotter,
    stream: *const ffi::Stream,
    destroy_spotter: ffi::DestroySpotter,
    destroy_stream: ffi::DestroyStream,
    create_stream: ffi::CreateStream,
    accept_waveform: ffi::AcceptWaveform,
    is_ready: ffi::IsReady,
    decode: ffi::Decode,
    reset: ffi::Reset,
    get_result: ffi::GetResult,
    destroy_result: ffi::DestroyResult,
    // Declared last so they are dropped last (after `Drop` has released the spotter).
    _capi: libloading::Library,
    _ort: libloading::Library,
}

// SAFETY: the spotter and stream are only ever used by one thread at a time (Atlas keeps the
// spotter behind a mutex); sherpa-onnx objects have no thread affinity.
unsafe impl Send for SherpaKws {}

impl SherpaKws {
    /// Load the C API from `engine_dir` and the model from `model_dir`. Fails with a plain reason
    /// when a library, a model file or the keyword's tokens are missing.
    pub fn load(engine_dir: &Path, model_dir: &Path, sensitivity: Sensitivity) -> Result<Self> {
        let (ort_path, capi_path) = find_libraries(engine_dir)
            .ok_or_else(|| AtlasError::Validation("the installed speech engine has no keyword-spotting library; remove it and download it again (Settings → Voice)".into()))?;
        let files: Vec<PathBuf> = MODEL_FILES
            .iter()
            .map(|n| find_file(model_dir, n).ok_or_else(|| AtlasError::Validation(format!("the wake-word model is incomplete ({n} is missing); remove it and download it again"))))
            .collect::<Result<_>>()?;
        check_tokens(&files[3])?;
        Self::load_files(&ort_path, &capi_path, &files[0], &files[1], &files[2], &files[3], sensitivity)
    }

    /// Load from explicit paths (used by `load` and by tests against a separately installed copy).
    pub fn load_files(ort: &Path, capi: &Path, encoder: &Path, decoder: &Path, joiner: &Path, tokens: &Path, sensitivity: Sensitivity) -> Result<Self> {
        use std::ffi::CString;
        let fail = |what: &str, e: &dyn std::fmt::Display| AtlasError::Internal(format!("the keyword spotter could not be loaded ({what}: {e})"));
        let cstr = |p: &Path| CString::new(p.to_string_lossy().as_bytes()).map_err(|_| AtlasError::Validation("a wake-word file path contains a NUL character".into()));
        // SAFETY: loading the verified sherpa-onnx 1.12.40 libraries; their initialisers have no
        // preconditions. Symbols are resolved with the exact signatures from c-api.h.
        unsafe {
            let ort_lib = open(ort).map_err(|e| fail("ONNX Runtime", &e))?;
            let capi_lib = open(capi).map_err(|e| fail("C API", &e))?;
            macro_rules! sym {
                ($name:literal, $t:ty) => {
                    *capi_lib.get::<$t>(concat!($name, "\0").as_bytes()).map_err(|e| fail($name, &e))?
                };
            }
            let create: ffi::Create = sym!("SherpaOnnxCreateKeywordSpotter", ffi::Create);
            let destroy_spotter: ffi::DestroySpotter = sym!("SherpaOnnxDestroyKeywordSpotter", ffi::DestroySpotter);
            let create_stream: ffi::CreateStream = sym!("SherpaOnnxCreateKeywordStream", ffi::CreateStream);
            let destroy_stream: ffi::DestroyStream = sym!("SherpaOnnxDestroyOnlineStream", ffi::DestroyStream);
            let accept_waveform: ffi::AcceptWaveform = sym!("SherpaOnnxOnlineStreamAcceptWaveform", ffi::AcceptWaveform);
            let is_ready: ffi::IsReady = sym!("SherpaOnnxIsKeywordStreamReady", ffi::IsReady);
            let decode: ffi::Decode = sym!("SherpaOnnxDecodeKeywordStream", ffi::Decode);
            let reset: ffi::Reset = sym!("SherpaOnnxResetKeywordStream", ffi::Reset);
            let get_result: ffi::GetResult = sym!("SherpaOnnxGetKeywordResult", ffi::GetResult);
            let destroy_result: ffi::DestroyResult = sym!("SherpaOnnxDestroyKeywordResult", ffi::DestroyResult);

            let (enc, dec, join, tok) = (cstr(encoder)?, cstr(decoder)?, cstr(joiner)?, cstr(tokens)?);
            let provider = CString::new("cpu").expect("static");
            let keywords = CString::new(format!("{KEYWORD_TOKENS} @{KEYWORD}")).expect("static");
            let (threshold, score) = sensitivity.params();
            let null = std::ptr::null();
            let config = ffi::KeywordSpotterConfig {
                feat_config: ffi::FeatureConfig { sample_rate: SAMPLE_RATE as i32, feature_dim: 80 },
                model_config: ffi::OnlineModelConfig {
                    transducer: ffi::OnlineTransducerModelConfig { encoder: enc.as_ptr(), decoder: dec.as_ptr(), joiner: join.as_ptr() },
                    paraformer: ffi::OnlineParaformerModelConfig { encoder: null, decoder: null },
                    zipformer2_ctc: ffi::OneModel { model: null },
                    tokens: tok.as_ptr(),
                    num_threads: 1,
                    provider: provider.as_ptr(),
                    debug: 0,
                    model_type: null,
                    modeling_unit: null,
                    bpe_vocab: null,
                    tokens_buf: null,
                    tokens_buf_size: 0,
                    nemo_ctc: ffi::OneModel { model: null },
                    t_one_ctc: ffi::OneModel { model: null },
                },
                max_active_paths: 4,
                num_trailing_blanks: 1,
                keywords_score: score,
                keywords_threshold: threshold,
                keywords_file: null,
                keywords_buf: keywords.as_ptr(),
                keywords_buf_size: keywords.as_bytes().len() as i32,
            };
            // sherpa-onnx copies every string while creating the spotter.
            let spotter = create(&config);
            if spotter.is_null() {
                return Err(AtlasError::Internal("the keyword spotter refused its configuration (model files or keyword)".into()));
            }
            let stream = create_stream(spotter);
            if stream.is_null() {
                destroy_spotter(spotter);
                return Err(AtlasError::Internal("the keyword spotter could not open a stream".into()));
            }
            Ok(Self {
                spotter,
                stream,
                destroy_spotter,
                destroy_stream,
                create_stream,
                accept_waveform,
                is_ready,
                decode,
                reset,
                get_result,
                destroy_result,
                _capi: capi_lib,
                _ort: ort_lib,
            })
        }
    }
}

impl KeywordSpotter for SherpaKws {
    fn name(&self) -> &'static str {
        "sherpa-onnx keyword spotter (zipformer, int8)"
    }

    fn accept(&mut self, samples: &[f32]) -> bool {
        let mut hit = false;
        // SAFETY: pointers were created by this library and are valid until `Drop`; `samples`
        // outlives the call, which copies it.
        unsafe {
            for block in samples.chunks(i32::MAX as usize) {
                (self.accept_waveform)(self.stream, SAMPLE_RATE as i32, block.as_ptr(), block.len() as i32);
            }
            while (self.is_ready)(self.spotter, self.stream) == 1 {
                (self.decode)(self.spotter, self.stream);
                let r = (self.get_result)(self.spotter, self.stream);
                if !r.is_null() {
                    let kw = (*r).keyword;
                    if !kw.is_null() && *kw != 0 {
                        hit = true;
                    }
                    (self.destroy_result)(r);
                }
                if hit {
                    (self.reset)(self.spotter, self.stream);
                }
            }
        }
        hit
    }

    fn reset(&mut self) {
        // A fresh stream drops all audio history (resetting keeps the encoder's state).
        // SAFETY: as in `accept`.
        unsafe {
            let fresh = (self.create_stream)(self.spotter);
            if !fresh.is_null() {
                (self.destroy_stream)(self.stream);
                self.stream = fresh;
            }
        }
    }
}

impl Drop for SherpaKws {
    fn drop(&mut self) {
        // SAFETY: created by this library, released exactly once, before the libraries unload.
        unsafe {
            (self.destroy_stream)(self.stream);
            (self.destroy_spotter)(self.spotter);
        }
    }
}

/// Every token of the keyword must be in the model's vocabulary, or the spotter would silently
/// never fire. Checked before loading so the reason is plain.
pub fn check_tokens(tokens_file: &Path) -> Result<()> {
    let text = std::fs::read_to_string(tokens_file).map_err(|e| AtlasError::Validation(format!("the wake-word vocabulary could not be read: {e}")))?;
    let vocab: std::collections::HashSet<&str> = text.lines().filter_map(|l| l.split_whitespace().next()).collect();
    match KEYWORD_TOKENS.split_whitespace().find(|t| !vocab.contains(t)) {
        Some(t) => Err(AtlasError::Validation(format!("the wake-word model does not know the token “{t}”; it is not the expected model"))),
        None => Ok(()),
    }
}

// ---------------------------------------------------------------------------------------------

/// Test-build stand-in: an 880 Hz tone that dominates for 300 ms counts as the keyword.
#[derive(Default)]
pub struct FixtureKws {
    pending: Vec<f32>,
    run_ms: u32,
    armed_after_quiet_ms: u32,
}

const FIXTURE_FRAME: usize = 320; // 20 ms
const FIXTURE_HZ: f32 = 880.0;

impl FixtureKws {
    /// Share of a frame's energy at 880 Hz (Goertzel), and its RMS level.
    fn frame(samples: &[f32]) -> (f32, f32) {
        let n = samples.len() as f32;
        // Evaluated at exactly 880 Hz (not the nearest DFT bin), so the test tone scores near 1.
        let coeff = 2.0 * (2.0 * std::f32::consts::PI * FIXTURE_HZ / SAMPLE_RATE as f32).cos();
        let (mut s1, mut s2) = (0.0f32, 0.0f32);
        let mut energy = 0.0f32;
        for &x in samples {
            let s0 = x + coeff * s1 - s2;
            s2 = s1;
            s1 = s0;
            energy += x * x;
        }
        let power = s1 * s1 + s2 * s2 - coeff * s1 * s2;
        let rms = (energy / n).sqrt();
        // A pure tone of amplitude A gives power ≈ (A·n/2)² and energy ≈ A²·n/2.
        let share = if energy > 1e-9 { (2.0 * power / (n * energy)).min(1.0) } else { 0.0 };
        (share, rms)
    }
}

impl KeywordSpotter for FixtureKws {
    fn name(&self) -> &'static str {
        "test-build stand-in (880 Hz tone)"
    }

    fn accept(&mut self, samples: &[f32]) -> bool {
        self.pending.extend_from_slice(samples);
        let mut hit = false;
        let mut used = 0;
        while self.pending.len() - used >= FIXTURE_FRAME {
            let (share, rms) = Self::frame(&self.pending[used..used + FIXTURE_FRAME]);
            used += FIXTURE_FRAME;
            if share > 0.6 && rms > 0.02 {
                self.run_ms += 20;
                if self.run_ms >= 300 && self.armed_after_quiet_ms == 0 {
                    hit = true;
                    self.armed_after_quiet_ms = 200; // re-arms after 200 ms without the tone
                }
            } else {
                self.run_ms = 0;
                self.armed_after_quiet_ms = self.armed_after_quiet_ms.saturating_sub(20);
            }
        }
        self.pending.drain(..used);
        hit
    }

    fn reset(&mut self) {
        // Drop the audio heard so far, but a tone that is still sounding must stop before it can
        // count again (like a word that has already been heard).
        self.pending.clear();
        self.run_ms = 0;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tone(hz: f32, ms: u32, amp: f32) -> Vec<f32> {
        (0..(SAMPLE_RATE * ms / 1000)).map(|i| amp * (2.0 * std::f32::consts::PI * hz * i as f32 / SAMPLE_RATE as f32).sin()).collect()
    }

    #[test]
    fn presets_are_ordered_from_strict_to_responsive() {
        let (lt, ls) = Sensitivity::Low.params();
        let (bt, bs) = Sensitivity::Balanced.params();
        let (ht, hs) = Sensitivity::High.params();
        assert!(lt >= bt && bt >= ht);
        assert!(ls <= bs && bs <= hs);
        assert_eq!(Sensitivity::default(), Sensitivity::Balanced);
    }

    #[test]
    fn the_stand_in_hears_only_its_test_tone_and_only_once_per_tone() {
        let mut k = FixtureKws::default();
        // Speech-like 180 Hz signal (the fixture microphone) and silence: never.
        assert!(!k.accept(&tone(180.0, 2000, 0.25)));
        assert!(!k.accept(&vec![0.0; 16_000]));
        // A short 880 Hz blip (under 300 ms): never.
        assert!(!k.accept(&tone(880.0, 200, 0.3)));
        assert!(!k.accept(&vec![0.0; 8_000]));
        // A 600 ms tone, fed in 100 ms blocks: exactly one detection.
        let t = tone(880.0, 600, 0.3);
        let hits = t.chunks(1600).filter(|b| k.accept(b)).count();
        assert_eq!(hits, 1);
        // After a pause it can fire again.
        assert!(!k.accept(&vec![0.0; 8_000]));
        assert!(tone(880.0, 400, 0.3).chunks(1600).any(|b| k.accept(b)));
    }

    #[test]
    fn the_vocabulary_check_names_a_missing_token() {
        let dir = std::env::temp_dir().join(format!("atlas-kws-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let f = dir.join("tokens.txt");
        std::fs::write(&f, "<blk> 0\n▁AT 1\nLA 2\nS 3\n").unwrap();
        assert!(check_tokens(&f).is_ok());
        std::fs::write(&f, "<blk> 0\n▁AT 1\nS 3\n").unwrap();
        assert!(check_tokens(&f).unwrap_err().to_string().contains("LA"));
        let _ = std::fs::remove_dir_all(dir);
    }

    /// The real spotter through the C API, against a sherpa-onnx 1.12.40 install and the model
    /// (opt-in: ATLAS_KWS_LIB_DIR = folder with the C API and ONNX Runtime, ATLAS_KWS_MODEL_DIR =
    /// unpacked model, ATLAS_KWS_WAV_DIR = 16 kHz mono WAVs named pos-*.wav / neg-*.wav).
    #[test]
    #[ignore]
    fn real_spotter_hears_atlas_and_ignores_other_speech() {
        let lib = PathBuf::from(std::env::var("ATLAS_KWS_LIB_DIR").expect("ATLAS_KWS_LIB_DIR"));
        let model = PathBuf::from(std::env::var("ATLAS_KWS_MODEL_DIR").expect("ATLAS_KWS_MODEL_DIR"));
        let wavs = PathBuf::from(std::env::var("ATLAS_KWS_WAV_DIR").expect("ATLAS_KWS_WAV_DIR"));
        let mut k = SherpaKws::load(&lib, &model, Sensitivity::Balanced).expect("load");
        let (mut pos, mut pos_hit, mut neg, mut neg_hit) = (0, 0, 0, 0);
        let mut times = vec![];
        for e in std::fs::read_dir(&wavs).unwrap().flatten() {
            let name = e.file_name().to_string_lossy().to_string();
            let Ok(bytes) = std::fs::read(e.path()) else { continue };
            let Ok(pcm) = crate::voice::wav::decode(&bytes) else { continue };
            assert_eq!(pcm.sample_rate, SAMPLE_RATE, "{name}");
            let samples: Vec<f32> = pcm.samples.iter().map(|&s| s as f32 / 32768.0).collect();
            k.reset();
            let mut hit = false;
            for b in samples.chunks(1600) {
                let t0 = std::time::Instant::now();
                hit |= k.accept(b);
                times.push(t0.elapsed().as_secs_f64() * 1000.0);
            }
            if name.starts_with("pos-") {
                pos += 1;
                pos_hit += hit as u32;
            } else if name.starts_with("neg-") {
                neg += 1;
                neg_hit += hit as u32;
            }
        }
        times.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let p = |q: f64| times[((times.len() - 1) as f64 * q) as usize];
        println!("positives {pos_hit}/{pos}, negatives triggered {neg_hit}/{neg}, ms per 100 ms block: median {:.3}, p95 {:.3}", p(0.5), p(0.95));
        assert!(pos > 0 && neg > 0);
        assert!(pos_hit * 10 >= pos * 7, "detected {pos_hit}/{pos}");
        assert!(neg_hit * 10 <= neg, "false triggers {neg_hit}/{neg}");
    }
}
