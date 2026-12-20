use std::fmt::Write as FmtWrite;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone, PartialEq)]
struct CpuStat {
    idle_ticks: u64,
    total_ticks: u64,
    frequency_khz: Option<u64>,
}

#[derive(Debug, Clone, PartialEq)]
struct ThermalReading {
    name: String,
    celsius: f64,
}

#[derive(Debug, Clone, PartialEq)]
struct ZramStat {
    total_kib: u64,
    used_kib: u64,
    devices: Vec<String>,
}

#[derive(Debug, Clone, PartialEq)]
struct Telemetry {
    time_ms: u128,
    cpu: Option<Vec<Option<CpuStat>>>,
    gpu_percent: Option<f64>,
    gpu_frequency_khz: Option<u64>,
    touch_report_hz: Option<u64>,
    battery_temp_c: Option<f64>,
    cpu_temp_c: Option<f64>,
    gpu_temp_c: Option<f64>,
    temperatures: Vec<ThermalReading>,
    ram_total_kib: Option<u64>,
    ram_available_kib: Option<u64>,
    swap_total_kib: Option<u64>,
    swap_used_kib: Option<u64>,
    zram_total_kib: Option<u64>,
    zram_used_kib: Option<u64>,
    zram_physical_kib: Option<u64>,
    zram_algorithm: Option<String>,
    charging: Option<bool>,
    charge_type: Option<String>,
    fast_charge: Option<bool>,
    input_suspended: Option<bool>,
    charge_control_end_threshold: Option<u64>,
    psi_some_avg10: Option<f64>,
    psi_full_avg10: Option<f64>,
    refresh_hz: Option<u64>,
    brightness_percent: Option<f64>,
    battery_stats: [Option<i64>; 7],
}

impl Telemetry {
    fn sample() -> Self {
        let time_ms = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_millis())
            .unwrap_or(0);

        let meminfo = read_text("/proc/meminfo");
        let memory = meminfo.as_deref().and_then(parse_meminfo);
        let swaps = read_text("/proc/swaps")
            .as_deref()
            .and_then(parse_proc_swaps);
        let zram_devices = list_zram_devices();
        let thermal = sample_thermal_zones();
        let battery = sample_battery();

        let swap_total_kib = memory.as_ref().and_then(|value| value.swap_total_kib);
        let swap_used_kib = memory
            .as_ref()
            .and_then(|value| Some(value.swap_total_kib?.saturating_sub(value.swap_free_kib?)));

        let zram_total_kib = swaps.as_ref().map(|value| value.total_kib);
        let zram_used_kib = swaps.as_ref().map(|value| value.used_kib);
        let zram_physical_kib = sum_zram_physical_kib(&zram_devices);
        let zram_algorithm = selected_zram_algorithm(&zram_devices);
        let battery_controls = sample_battery_controls(Path::new("/sys/class/power_supply"));
        let memory_pressure = read_text("/proc/pressure/memory")
            .as_deref()
            .and_then(parse_memory_pressure);

        Self {
            time_ms,
            cpu: read_text("/proc/stat")
                .and_then(|text| parse_cpu_stat(&text, read_cpu_frequency_khz)),
            gpu_percent: sample_gpu_utilization(),
            gpu_frequency_khz: sample_gpu_frequency_khz(),
            touch_report_hz: sample_touch_report_hz(),
            battery_temp_c: battery.0,
            cpu_temp_c: hottest_matching_temp(&thermal, is_cpu_zone),
            gpu_temp_c: hottest_matching_temp(&thermal, is_gpu_zone),
            temperatures: thermal,
            ram_total_kib: memory.as_ref().and_then(|value| value.ram_total_kib),
            ram_available_kib: memory.as_ref().and_then(|value| value.ram_available_kib),
            swap_total_kib,
            swap_used_kib,
            zram_total_kib,
            zram_used_kib,
            zram_physical_kib,
            zram_algorithm,
            charging: battery.1,
            charge_type: battery_controls.charge_type,
            fast_charge: battery_controls.fast_charge,
            input_suspended: battery_controls.input_suspended,
            charge_control_end_threshold: battery_controls.charge_control_end_threshold,
            psi_some_avg10: memory_pressure.as_ref().and_then(|value| value.some_avg10),
            psi_full_avg10: memory_pressure.as_ref().and_then(|value| value.full_avg10),
            refresh_hz: sample_refresh_rate_hz(),
            brightness_percent: sample_brightness_percent(),
            battery_stats: sample_battery_stats(),
        }
    }

    fn to_json(&self) -> String {
        let mut out = String::with_capacity(1024);
        let _ = write!(out, "{{\"time\":{},\"cpu\":", self.time_ms);
        match &self.cpu {
            Some(cores) => {
                out.push('[');
                for (index, core) in cores.iter().enumerate() {
                    if index > 0 {
                        out.push(',');
                    }
                    match core {
                        Some(core) => {
                            let _ = write!(out, "[{}, {},", core.idle_ticks, core.total_ticks);
                            write_optional_number(&mut out, core.frequency_khz);
                            out.push(']');
                        }
                        None => out.push_str("[null,null,null]"),
                    }
                }
                out.push(']');
            }
            None => out.push_str("null"),
        }

        out.push_str(",\"gpu\":");
        write_optional_float(&mut out, self.gpu_percent, 1);
        out.push_str(",\"gpuKHz\":");
        write_optional_number(&mut out, self.gpu_frequency_khz);
        out.push_str(",\"touchHz\":");
        write_optional_number(&mut out, self.touch_report_hz);
        out.push_str(",\"temp\":");
        write_optional_float(&mut out, self.battery_temp_c, 1);
        out.push_str(",\"cpuTemp\":");
        write_optional_float(&mut out, self.cpu_temp_c, 1);
        out.push_str(",\"gpuTemp\":");
        write_optional_float(&mut out, self.gpu_temp_c, 1);
        out.push_str(",\"temps\":[");
        for (index, reading) in self.temperatures.iter().enumerate() {
            if index > 0 {
                out.push(',');
            }
            out.push('[');
            write_json_string(&mut out, &reading.name);
            out.push(',');
            write_float(&mut out, reading.celsius, 1);
            out.push(']');
        }
        out.push_str("],\"ramTotal\":");
        write_optional_number(&mut out, self.ram_total_kib);
        out.push_str(",\"ramAvail\":");
        write_optional_number(&mut out, self.ram_available_kib);
        out.push_str(",\"swapTotal\":");
        write_optional_number(&mut out, self.swap_total_kib);
        out.push_str(",\"swapUsed\":");
        write_optional_number(&mut out, self.swap_used_kib);
        out.push_str(",\"zramTotal\":");
        write_optional_number(&mut out, self.zram_total_kib);
        out.push_str(",\"zramUsed\":");
        write_optional_number(&mut out, self.zram_used_kib);
        out.push_str(",\"zramPhys\":");
        write_optional_number(&mut out, self.zram_physical_kib);
        out.push_str(",\"zramAlgo\":");
        write_optional_string(&mut out, self.zram_algorithm.as_deref());
        out.push_str(",\"charging\":");
        write_optional_bool(&mut out, self.charging);
        out.push_str(",\"chargeType\":");
        write_optional_string(&mut out, self.charge_type.as_deref());
        out.push_str(",\"fastCharge\":");
        write_optional_bool(&mut out, self.fast_charge);
        out.push_str(",\"inputSuspended\":");
        write_optional_bool(&mut out, self.input_suspended);
        out.push_str(",\"chargeControlEndThreshold\":");
        write_optional_number(&mut out, self.charge_control_end_threshold);
        out.push_str(",\"psiSomeAvg10\":");
        write_optional_float(&mut out, self.psi_some_avg10, 1);
        out.push_str(",\"psiFullAvg10\":");
        write_optional_float(&mut out, self.psi_full_avg10, 1);
        out.push_str(",\"hz\":");
        write_optional_number(&mut out, self.refresh_hz);
        out.push_str(",\"brightness\":");
        write_optional_float(&mut out, self.brightness_percent, 1);
        for (key, value) in [
            "capacity",
            "microamps",
            "microvolts",
            "cycles",
            "fullUAh",
            "designUAh",
            "soh",
        ]
        .iter()
        .zip(self.battery_stats)
        {
            let _ = write!(out, ",\"{}\":", key);
            match value {
                Some(v) => {
                    let _ = write!(out, "{}", v);
                }
                None => out.push_str("null"),
            }
        }
        out.push('}');
        out
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct MemoryStat {
    ram_total_kib: Option<u64>,
    ram_available_kib: Option<u64>,
    swap_total_kib: Option<u64>,
    swap_free_kib: Option<u64>,
}

#[derive(Debug, Clone, Copy, PartialEq)]
struct MemoryPressure {
    some_avg10: Option<f64>,
    full_avg10: Option<f64>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct BatteryControls {
    charge_type: Option<String>,
    fast_charge: Option<bool>,
    input_suspended: Option<bool>,
    charge_control_end_threshold: Option<u64>,
}

fn main() {
    let mut sample = Telemetry::sample();
    if std::env::args().nth(1).as_deref() == Some("brief") {
        sample.temperatures.clear();
    }
    println!("{}", sample.to_json());
}

fn read_text(path: impl AsRef<Path>) -> Option<String> {
    fs::read_to_string(path).ok()
}

fn parse_cpu_stat<F>(contents: &str, mut frequency_for_core: F) -> Option<Vec<Option<CpuStat>>>
where
    F: FnMut(u32) -> Option<u64>,
{
    let mut parsed: Vec<(u32, CpuStat)> = contents
        .lines()
        .filter_map(|line| {
            let mut fields = line.split_whitespace();
            let label = fields.next()?;
            let id = label.strip_prefix("cpu")?.parse::<u32>().ok()?;
            if id > 4095 {
                return None;
            }
            let counters: Vec<u64> = fields
                .map(str::parse::<u64>)
                .collect::<Result<_, _>>()
                .ok()?;
            if counters.len() < 4 {
                return None;
            }
            let idle_ticks = counters[3].saturating_add(counters.get(4).copied().unwrap_or(0));
            let total_ticks = counters
                .iter()
                .take(8)
                .fold(0_u64, |sum, value| sum.saturating_add(*value));
            Some((
                id,
                CpuStat {
                    idle_ticks,
                    total_ticks,
                    frequency_khz: frequency_for_core(id),
                },
            ))
        })
        .collect();

    if parsed.is_empty() {
        return None;
    }
    parsed.sort_by_key(|(id, _)| *id);
    let max_id = parsed.last()?.0 as usize;
    let mut cores = vec![None; max_id + 1];
    for (id, stat) in parsed {
        cores[id as usize] = Some(stat);
    }
    Some(cores)
}

fn read_cpu_frequency_khz(id: u32) -> Option<u64> {
    let base = format!("/sys/devices/system/cpu/cpu{}/cpufreq", id);
    read_first_number(&[
        PathBuf::from(&base).join("scaling_cur_freq"),
        PathBuf::from(&base).join("cpuinfo_cur_freq"),
    ])
}

fn read_first_number(paths: &[PathBuf]) -> Option<u64> {
    paths
        .iter()
        .find_map(|path| read_text(path).and_then(|text| text.trim().parse::<u64>().ok()))
}

fn parse_meminfo(contents: &str) -> Option<MemoryStat> {
    let mut ram_total_kib = None;
    let mut ram_available_kib = None;
    let mut swap_total_kib = None;
    let mut swap_free_kib = None;

    for line in contents.lines() {
        let mut fields = line.split_whitespace();
        let Some(raw_key) = fields.next() else {
            continue;
        };
        let key = raw_key.trim_end_matches(':');
        let value = fields.next().and_then(|item| item.parse::<u64>().ok());
        match key {
            "MemTotal" => ram_total_kib = value,
            "MemAvailable" => ram_available_kib = value,
            "SwapTotal" => swap_total_kib = value,
            "SwapFree" => swap_free_kib = value,
            _ => {}
        }
    }

    if ram_total_kib.is_none()
        && ram_available_kib.is_none()
        && swap_total_kib.is_none()
        && swap_free_kib.is_none()
    {
        None
    } else {
        Some(MemoryStat {
            ram_total_kib,
            ram_available_kib,
            swap_total_kib,
            swap_free_kib,
        })
    }
}

fn parse_memory_pressure(contents: &str) -> Option<MemoryPressure> {
    let mut some_avg10 = None;
    let mut full_avg10 = None;
    let mut saw_some = false;
    let mut saw_full = false;

    for line in contents.lines() {
        let mut fields = line.split_whitespace();
        let Some(kind) = fields.next() else {
            continue;
        };
        let target = match kind {
            "some" => {
                if saw_some {
                    return None;
                }
                saw_some = true;
                &mut some_avg10
            }
            "full" => {
                if saw_full {
                    return None;
                }
                saw_full = true;
                &mut full_avg10
            }
            _ => continue,
        };

        let mut saw_avg10 = false;
        for field in fields {
            if let Some(raw) = field.strip_prefix("avg10=") {
                if saw_avg10 {
                    return None;
                }
                saw_avg10 = true;
                *target = raw
                    .parse::<f64>()
                    .ok()
                    .filter(|value| value.is_finite() && (0.0..=100.0).contains(value));
            }
        }
    }

    (some_avg10.is_some() || full_avg10.is_some()).then_some(MemoryPressure {
        some_avg10,
        full_avg10,
    })
}

fn parse_proc_swaps(contents: &str) -> Option<ZramStat> {
    let expected = ["Filename", "Type", "Size", "Used", "Priority"];
    if !contents.lines().next()?.split_whitespace().eq(expected) {
        return None;
    }

    let mut result = ZramStat {
        total_kib: 0,
        used_kib: 0,
        devices: Vec::new(),
    };
    for line in contents.lines().skip(1) {
        let fields: Vec<&str> = line.split_whitespace().collect();
        if fields.is_empty() {
            continue;
        }
        if fields.len() < 5 {
            return None;
        }
        let Some(device) = zram_device_name(fields[0]) else {
            continue;
        };
        let size_kib = fields[2].parse::<u64>().ok()?;
        let used_kib = fields[3].parse::<u64>().ok()?;
        if size_kib == 0 || used_kib > size_kib {
            return None;
        }
        result.total_kib = result.total_kib.saturating_add(size_kib);
        result.used_kib = result.used_kib.saturating_add(used_kib);
        if !result.devices.iter().any(|existing| existing == &device) {
            result.devices.push(device);
        }
    }
    result.devices.sort();
    Some(result)
}

fn zram_device_name(path: &str) -> Option<String> {
    let basename = path.rsplit('/').next()?;
    let suffix = basename.strip_prefix("zram")?;
    if !suffix.is_empty() && suffix.bytes().all(|byte| byte.is_ascii_digit()) {
        Some(basename.to_owned())
    } else {
        None
    }
}

fn list_zram_devices() -> Vec<(String, PathBuf)> {
    let mut devices: Vec<(String, PathBuf)> = fs::read_dir("/sys/block")
        .ok()
        .into_iter()
        .flatten()
        .filter_map(Result::ok)
        .filter_map(|entry| {
            let name = entry.file_name().into_string().ok()?;
            let suffix = name.strip_prefix("zram")?;
            if suffix.is_empty() || !suffix.bytes().all(|byte| byte.is_ascii_digit()) {
                return None;
            }
            Some((name, entry.path()))
        })
        .collect();
    devices.sort_by(|left, right| left.0.cmp(&right.0));
    devices
}

fn sum_zram_physical_kib(devices: &[(String, PathBuf)]) -> Option<u64> {
    let mut found = false;
    let mut total = 0_u64;
    for (_, path) in devices {
        let Some(contents) = read_text(path.join("mm_stat")) else {
            continue;
        };
        let Some(value) = parse_mm_stat_physical_kib(&contents) else {
            continue;
        };
        found = true;
        total = total.saturating_add(value);
    }
    found.then_some(total)
}

fn parse_mm_stat_physical_kib(contents: &str) -> Option<u64> {
    let bytes = contents.split_whitespace().nth(2)?.parse::<u64>().ok()?;
    Some(bytes / 1024)
}

fn selected_zram_algorithm(devices: &[(String, PathBuf)]) -> Option<String> {
    let mut selected: Option<String> = None;
    for (_, path) in devices {
        let Some(contents) = read_text(path.join("comp_algorithm")) else {
            continue;
        };
        let Some(algorithm) = parse_selected_algorithm(&contents) else {
            continue;
        };
        match &selected {
            None => selected = Some(algorithm),
            Some(previous) if previous == &algorithm => {}
            Some(_) => return None,
        }
    }
    selected
}

fn parse_selected_algorithm(contents: &str) -> Option<String> {
    let start = contents.find('[')? + 1;
    let end = contents[start..].find(']')? + start;
    let name = contents[start..end].trim();
    (!name.is_empty()).then(|| name.to_owned())
}

fn sample_thermal_zones() -> Vec<ThermalReading> {
    let mut readings = Vec::new();
    let Ok(entries) = fs::read_dir("/sys/class/thermal") else {
        return readings;
    };
    for entry in entries.filter_map(Result::ok) {
        let name = entry.file_name().to_string_lossy().into_owned();
        if !name.starts_with("thermal_zone") {
            continue;
        }
        let path = entry.path();
        let Some(raw) =
            read_text(path.join("temp")).and_then(|text| text.trim().parse::<i64>().ok())
        else {
            continue;
        };
        let zone_name = read_text(path.join("type"))
            .map(|text| text.trim().to_owned())
            .filter(|text| !text.is_empty())
            .unwrap_or(name);
        if let Some(celsius) = thermal_millidegrees_to_celsius(raw) {
            readings.push(ThermalReading {
                name: zone_name,
                celsius,
            });
        }
    }
    readings.sort_by(|left, right| left.name.cmp(&right.name));
    readings
}

fn thermal_millidegrees_to_celsius(raw: i64) -> Option<f64> {
    // Linux thermal-zone ABI reports millidegrees Celsius. Keep implausibly
    // large values out of the UI instead of treating sentinel errors as heat.
    if !(-100_000..=200_000).contains(&raw) {
        return None;
    }
    Some(raw as f64 / 1000.0)
}

fn sample_battery_stats() -> [Option<i64>; 7] {
    read_battery_stats(Path::new("/sys/class/power_supply"))
}

fn read_battery_stats(base: &Path) -> [Option<i64>; 7] {
    [
        ("battery/capacity", 0..=100),
        ("battery/current_now", -20_000_000..=20_000_000),
        ("battery/voltage_now", 1_000_000..=10_000_000),
        ("battery/cycle_count", 0..=100_000),
        ("battery/charge_full", 100_000..=20_000_000),
        ("battery/charge_full_design", 100_000..=20_000_000),
        ("bms/soh", 1..=100),
    ]
    .map(|(name, bounds)| {
        read_text(base.join(name))?
            .trim()
            .parse::<i64>()
            .ok()
            .filter(|n| bounds.contains(n))
    })
}

fn sample_battery_controls(base: &Path) -> BatteryControls {
    BatteryControls {
        charge_type: read_text(base.join("usb/real_type"))
            .as_deref()
            .and_then(parse_charge_type),
        fast_charge: read_text(base.join("bms/fastcharge_mode"))
            .as_deref()
            .and_then(parse_binary_status),
        input_suspended: ["usb/input_suspend", "battery/input_suspend"]
            .iter()
            .find_map(|path| {
                read_text(base.join(path))
                    .as_deref()
                    .and_then(parse_binary_status)
            }),
        charge_control_end_threshold: read_text(base.join("battery/charge_control_end_threshold"))
            .and_then(|text| text.trim().parse::<u64>().ok())
            .filter(|value| *value <= 100),
    }
}

fn parse_binary_status(contents: &str) -> Option<bool> {
    match contents.trim() {
        "0" => Some(false),
        "1" => Some(true),
        _ => None,
    }
}

fn parse_charge_type(contents: &str) -> Option<String> {
    let value = contents.trim();
    if value.is_empty() || value.len() > 32 || !value.is_ascii() {
        return None;
    }
    match value.to_ascii_uppercase().as_str() {
        "USB" => Some("USB".to_owned()),
        "USB_ACA" => Some("USB_ACA".to_owned()),
        "USB_CDP" => Some("USB_CDP".to_owned()),
        "USB_DCP" => Some("USB_DCP".to_owned()),
        "USB_FLOAT" => Some("USB_FLOAT".to_owned()),
        "USB_HVDCP" => Some("USB_HVDCP".to_owned()),
        "USB_HVDCP_3" => Some("USB_HVDCP_3".to_owned()),
        "USB_PD" => Some("USB_PD".to_owned()),
        "USB_PD_DRP" => Some("USB_PD_DRP".to_owned()),
        "USB_PD_PPS" => Some("USB_PD_PPS".to_owned()),
        "USB_TYPE_C" => Some("USB_TYPE_C".to_owned()),
        "WIRELESS" => Some("Wireless".to_owned()),
        "DOCK" => Some("Dock".to_owned()),
        "UNKNOWN" => Some("Unknown".to_owned()),
        _ => None,
    }
}

fn sample_battery() -> (Option<f64>, Option<bool>) {
    let Ok(entries) = fs::read_dir("/sys/class/power_supply") else {
        return (None, None);
    };
    let mut batteries: Vec<PathBuf> = entries
        .filter_map(Result::ok)
        .filter_map(|entry| {
            let path = entry.path();
            let name = entry.file_name().to_string_lossy().to_ascii_lowercase();
            let kind = read_text(path.join("type")).map(|text| text.trim().to_ascii_lowercase());
            (kind.as_deref() == Some("battery") || name.contains("battery") || name == "bms")
                .then_some(path)
        })
        .collect();
    batteries.sort();

    for path in batteries {
        let temperature = read_text(path.join("temp"))
            .and_then(|text| text.trim().parse::<i64>().ok())
            .and_then(power_supply_temp_to_celsius);
        let charging = read_text(path.join("status")).and_then(|text| {
            match text.trim().to_ascii_lowercase().as_str() {
                "charging" => Some(true),
                "discharging" | "full" | "not charging" => Some(false),
                _ => None,
            }
        });
        if temperature.is_some() || charging.is_some() {
            return (temperature, charging);
        }
    }
    (None, None)
}

fn power_supply_temp_to_celsius(raw: i64) -> Option<f64> {
    // The power_supply ABI uses tenths of a degree; tolerate vendor nodes
    // that expose whole Celsius or millidegrees instead.
    if !(-100_000..=200_000).contains(&raw) {
        return None;
    }
    let magnitude = raw.unsigned_abs();
    let value = if magnitude >= 10_000 {
        raw as f64 / 1000.0
    } else if magnitude >= 100 {
        raw as f64 / 10.0
    } else {
        raw as f64
    };
    Some(value)
}

fn hottest_matching_temp<F>(readings: &[ThermalReading], predicate: F) -> Option<f64>
where
    F: Fn(&str) -> bool,
{
    readings
        .iter()
        .filter(|reading| predicate(&reading.name))
        .map(|reading| reading.celsius)
        .reduce(f64::max)
}

fn is_cpu_zone(name: &str) -> bool {
    let name = name.to_ascii_lowercase();
    name.contains("cpu") || name.contains("soc")
}

fn is_gpu_zone(name: &str) -> bool {
    name.to_ascii_lowercase().contains("gpu")
}

fn sample_gpu_utilization() -> Option<f64> {
    // MediaTek GED exposes `loading blocking idle`; the first field is load.
    // Require the complete row so the idle field cannot be mistaken for load.
    if let Some(value) = read_text("/sys/kernel/ged/hal/gpu_utilization")
        .and_then(|text| parse_ged_gpu_loading(&text))
    {
        return Some(value);
    }
    if let Some(value) = read_text("/sys/kernel/ged/hal/gpu_utilization_percent")
        .and_then(|text| parse_gpu_percent(&text))
    {
        return Some(value);
    }

    let Ok(entries) = fs::read_dir("/sys/class/devfreq") else {
        return None;
    };
    let mut paths: Vec<PathBuf> = entries
        .filter_map(Result::ok)
        .filter_map(|entry| {
            let name = entry.file_name().to_string_lossy().to_ascii_lowercase();
            (name.contains("gpu") || name.contains("mali") || name.contains("gpufreq"))
                .then(|| entry.path().join("load"))
        })
        .collect();
    paths.sort();
    paths
        .iter()
        .find_map(|path| read_text(path).and_then(|text| parse_gpu_percent(&text)))
}

fn parse_ged_gpu_loading(contents: &str) -> Option<f64> {
    let values: Vec<f64> = contents
        .split_whitespace()
        .map(str::parse::<f64>)
        .collect::<Result<_, _>>()
        .ok()?;
    if values.len() != 3 || values.iter().any(|value| !value.is_finite()) {
        return None;
    }
    let [loading, blocking, idle] = values.as_slice() else {
        return None;
    };
    if !(0.0..=100.0).contains(loading)
        || !(0.0..=100.0).contains(blocking)
        || !(0.0..=100.0).contains(idle)
    {
        return None;
    }
    ((*loading + *blocking + *idle - 100.0).abs() <= 1.0).then_some(*loading)
}

fn parse_gpu_percent(contents: &str) -> Option<f64> {
    let normalized = contents.trim();
    if normalized.is_empty() {
        return None;
    }
    if let Ok(value) = normalized.parse::<f64>() {
        return (value.is_finite() && (0.0..=100.0).contains(&value)).then_some(value);
    }

    let mut numbers = Vec::new();
    let bytes = normalized.as_bytes();
    let mut index = 0;
    while index < bytes.len() {
        if !bytes[index].is_ascii_digit() {
            index += 1;
            continue;
        }
        let start = index;
        index += 1;
        while index < bytes.len() && (bytes[index].is_ascii_digit() || bytes[index] == b'.') {
            index += 1;
        }
        let value = normalized[start..index].parse::<f64>().ok()?;
        let has_percent = normalized[index..].trim_start().starts_with('%');
        numbers.push((value, has_percent));
    }
    let candidates: Vec<f64> = numbers
        .iter()
        .filter_map(|(value, has_percent)| has_percent.then_some(*value))
        .collect();
    let value = if candidates.len() == 1 {
        candidates[0]
    } else if numbers.len() == 1 {
        numbers[0].0
    } else {
        return None;
    };
    (value.is_finite() && (0.0..=100.0).contains(&value)).then_some(value)
}

fn sample_gpu_frequency_khz() -> Option<u64> {
    let Ok(entries) = fs::read_dir("/sys/class/devfreq") else {
        return None;
    };
    let mut paths: Vec<PathBuf> = entries
        .filter_map(Result::ok)
        .filter_map(|entry| {
            let name = entry.file_name().to_string_lossy().to_ascii_lowercase();
            (name.contains("gpu") || name.contains("mali") || name.contains("gpufreq"))
                .then(|| entry.path().join("cur_freq"))
        })
        .collect();
    paths.sort();
    for path in paths {
        let Some(raw) = read_text(&path).and_then(|text| text.trim().parse::<u64>().ok()) else {
            continue;
        };
        if raw > 0 {
            // devfreq cur_freq is in Hz; some vendor implementations expose kHz.
            return Some(if raw >= 10_000_000 { raw / 1000 } else { raw });
        }
    }
    None
}

fn sample_touch_report_hz() -> Option<u64> {
    const TOUCH_PATH: &str = "/sys/devices/platform/goodix_ts.0/switch_report_rate";
    read_text(TOUCH_PATH).and_then(|text| parse_touch_report_hz(&text))
}

fn parse_touch_report_hz(contents: &str) -> Option<u64> {
    let lower = contents.to_ascii_lowercase();
    let marker = lower.find("hz")?;
    let prefix = &lower[..marker];
    let mut start = prefix.len();
    while start > 0 && prefix.as_bytes()[start - 1].is_ascii_digit() {
        start -= 1;
    }
    let value = prefix[start..].parse::<u64>().ok()?;
    (1..=2000).contains(&value).then_some(value)
}

fn sample_refresh_rate_hz() -> Option<u64> {
    const DIRECT_PATHS: [&str; 1] = ["/sys/class/graphics/fb0/mode"];
    for path in DIRECT_PATHS {
        if let Some(value) = read_text(path).and_then(|text| parse_refresh_hz(&text)) {
            return Some(value);
        }
    }

    let Ok(entries) = fs::read_dir("/sys/class/drm") else {
        return None;
    };
    let mut paths = Vec::new();
    for entry in entries.filter_map(Result::ok) {
        let path = entry.path();
        for filename in ["active_mode", "current_mode", "current_fps", "refresh_rate"] {
            paths.push(path.join(filename));
        }
    }
    paths.sort();
    paths
        .iter()
        .find_map(|path| read_text(path).and_then(|text| parse_refresh_hz(&text)))
}

fn parse_refresh_hz(contents: &str) -> Option<u64> {
    let text = contents.trim();
    if text.is_empty() {
        return None;
    }
    if let Ok(value) = text
        .trim_end_matches(|character: char| character.is_ascii_alphabetic())
        .trim()
        .parse::<f64>()
    {
        return valid_refresh_hz(value);
    }

    let lower = text.to_ascii_lowercase();
    let marker = ["@", "fps", "hz", "p-", "i-", "x"]
        .iter()
        .any(|token| lower.contains(token));
    if !marker {
        return None;
    }
    let mut last = None;
    let bytes = text.as_bytes();
    let mut index = 0;
    while index < bytes.len() {
        if !bytes[index].is_ascii_digit() {
            index += 1;
            continue;
        }
        let start = index;
        index += 1;
        while index < bytes.len() && (bytes[index].is_ascii_digit() || bytes[index] == b'.') {
            index += 1;
        }
        if let Ok(value) = text[start..index].parse::<f64>() {
            last = Some(value);
        }
    }
    valid_refresh_hz(last?)
}

fn valid_refresh_hz(value: f64) -> Option<u64> {
    (value.is_finite() && (1.0..=240.0).contains(&value)).then_some(value.round() as u64)
}

fn sample_brightness_percent() -> Option<f64> {
    let mut paths = vec![PathBuf::from("/sys/class/leds/lcd-backlight")];
    if let Ok(entries) = fs::read_dir("/sys/class/backlight") {
        paths.extend(entries.filter_map(Result::ok).map(|entry| entry.path()));
    }
    for path in paths {
        let current =
            read_text(path.join("brightness")).and_then(|text| text.trim().parse::<u64>().ok());
        let maximum =
            read_text(path.join("max_brightness")).and_then(|text| text.trim().parse::<u64>().ok());
        if let (Some(current), Some(maximum)) = (current, maximum.filter(|value| *value > 0)) {
            if current > maximum {
                continue;
            }
            let percent = (current as f64 / maximum as f64) * 100.0;
            return percent.is_finite().then_some(percent);
        }
    }
    None
}

fn write_optional_number(out: &mut String, value: Option<u64>) {
    match value {
        Some(value) => {
            let _ = write!(out, "{}", value);
        }
        None => out.push_str("null"),
    }
}

fn write_optional_float(out: &mut String, value: Option<f64>, decimals: usize) {
    match value.filter(|number| number.is_finite()) {
        Some(value) => write_float(out, value, decimals),
        None => out.push_str("null"),
    }
}

fn write_float(out: &mut String, value: f64, decimals: usize) {
    let _ = write!(out, "{value:.decimals$}");
}

fn write_optional_string(out: &mut String, value: Option<&str>) {
    match value {
        Some(value) => write_json_string(out, value),
        None => out.push_str("null"),
    }
}

fn write_optional_bool(out: &mut String, value: Option<bool>) {
    match value {
        Some(true) => out.push_str("true"),
        Some(false) => out.push_str("false"),
        None => out.push_str("null"),
    }
}

fn write_json_string(out: &mut String, value: &str) {
    out.push('"');
    for character in value.chars() {
        match character {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            character if character.is_control() => {
                let _ = write!(out, "\\u{:04x}", character as u32);
            }
            character => out.push(character),
        }
    }
    out.push('"');
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cpu_parser_uses_idle_plus_iowait_and_skips_aggregate() {
        let fixture = "cpu  100 2 30 400 5 6 7 8 900 1\ncpu0 10 2 3 40 5 6 7 8 100 1\ncpu1 20 0 4 60 2 0 0 0\n";
        let parsed = parse_cpu_stat(fixture, |id| (id == 0).then_some(1_200_000)).unwrap();
        assert_eq!(
            parsed,
            vec![
                Some(CpuStat {
                    idle_ticks: 45,
                    total_ticks: 81,
                    frequency_khz: Some(1_200_000),
                }),
                Some(CpuStat {
                    idle_ticks: 62,
                    total_ticks: 86,
                    frequency_khz: None,
                }),
            ]
        );
    }

    #[test]
    fn cpu_parser_keeps_offline_core_ids_as_null_slots() {
        let fixture = "cpu0 1 0 2 3 0 0 0 0\ncpu2 4 0 5 6 0 0 0 0\n";
        let parsed = parse_cpu_stat(fixture, |_| None).unwrap();
        assert_eq!(parsed[0].as_ref().unwrap().total_ticks, 6);
        assert_eq!(parsed[1], None);
        assert_eq!(parsed[2].as_ref().unwrap().total_ticks, 15);
    }

    #[test]
    fn cpu_parser_returns_none_without_per_core_rows() {
        assert_eq!(parse_cpu_stat("cpu 1 2 3 4\n", |_| None), None);
    }

    #[test]
    fn meminfo_values_remain_in_kib_and_allow_missing_keys() {
        let fixture =
            "MemTotal: 8123456 kB\nMemAvailable: 4123000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n";
        assert_eq!(
            parse_meminfo(fixture),
            Some(MemoryStat {
                ram_total_kib: Some(8_123_456),
                ram_available_kib: Some(4_123_000),
                swap_total_kib: Some(0),
                swap_free_kib: Some(0),
            })
        );
        assert_eq!(
            parse_meminfo("MemTotal: 100 kB\n"),
            Some(MemoryStat {
                ram_total_kib: Some(100),
                ram_available_kib: None,
                swap_total_kib: None,
                swap_free_kib: None,
            })
        );
    }

    #[test]
    fn memory_pressure_reads_both_avg10_lines_and_rejects_bad_values() {
        assert_eq!(
            parse_memory_pressure(
                "some avg10=1.25 avg60=0.90 avg300=0.40 total=1000\nfull avg10=0.05 avg60=0.02 avg300=0.01 total=20\n"
            ),
            Some(MemoryPressure {
                some_avg10: Some(1.25),
                full_avg10: Some(0.05),
            })
        );
        assert_eq!(
            parse_memory_pressure("some avg10=101.0 avg60=99\nfull avg10=NaN avg60=0\n"),
            None
        );
        assert_eq!(
            parse_memory_pressure("some avg10=2.5 avg60=1\n"),
            Some(MemoryPressure {
                some_avg10: Some(2.5),
                full_avg10: None,
            })
        );
        assert_eq!(parse_memory_pressure("some avg10=2 avg10=3\n"), None);
    }

    #[test]
    fn proc_swaps_counts_only_active_zram_rows() {
        let fixture = concat!(
            "Filename\tType\tSize\tUsed\tPriority\n",
            "/dev/block/zram0\tpartition\t8388608\t1024\t100\n",
            "/dev/block/zram1\tpartition\t4194304\t2048\t90\n",
            "/dev/block/dm-2\tpartition\t262144\t512\t-2\n",
        );
        assert_eq!(
            parse_proc_swaps(fixture),
            Some(ZramStat {
                total_kib: 12_582_912,
                used_kib: 3_072,
                devices: vec!["zram0".to_owned(), "zram1".to_owned()],
            })
        );
        assert_eq!(
            parse_proc_swaps("Filename\tType\tSize\tUsed\tPriority\n"),
            Some(ZramStat {
                total_kib: 0,
                used_kib: 0,
                devices: vec![],
            })
        );
    }

    #[test]
    fn reject_malformed_swap_information() {
        assert_eq!(parse_proc_swaps("Permission denied"), None);
        assert_eq!(
            parse_proc_swaps(
                "Filename Type Size Used Priority\n/dev/block/zram0 partition 12 35 -1"
            ),
            None
        );
    }

    #[test]
    fn zram_parsers_read_selected_algorithm_and_physical_kib() {
        assert_eq!(
            parse_selected_algorithm("lzo [zstd] lz4\n"),
            Some("zstd".to_owned())
        );
        assert_eq!(parse_selected_algorithm("zstd lz4\n"), None);
        assert_eq!(
            parse_mm_stat_physical_kib("4096 2048 3072 0 0 1 0 0 0"),
            Some(3)
        );
    }

    #[test]
    fn zram_selected_algorithm_is_null_when_devices_disagree() {
        let first =
            std::env::temp_dir().join(format!("kyroo-metrics-test-{}-zram0", std::process::id()));
        let second =
            std::env::temp_dir().join(format!("kyroo-metrics-test-{}-zram1", std::process::id()));
        std::fs::create_dir_all(&first).unwrap();
        std::fs::create_dir_all(&second).unwrap();
        std::fs::write(first.join("comp_algorithm"), "[zstd] lz4\n").unwrap();
        std::fs::write(second.join("comp_algorithm"), "[lz4] zstd\n").unwrap();
        let devices = vec![
            ("zram0".to_owned(), first.clone()),
            ("zram1".to_owned(), second.clone()),
        ];
        assert_eq!(selected_zram_algorithm(&devices), None);
        let _ = std::fs::remove_file(first.join("comp_algorithm"));
        let _ = std::fs::remove_file(second.join("comp_algorithm"));
        let _ = std::fs::remove_dir(first);
        let _ = std::fs::remove_dir(second);
    }

    #[test]
    fn temperature_parsers_convert_standard_and_vendor_units() {
        assert_eq!(thermal_millidegrees_to_celsius(36_600), Some(36.6));
        assert_eq!(thermal_millidegrees_to_celsius(250_001), None);
        assert_eq!(power_supply_temp_to_celsius(366), Some(36.6));
        assert_eq!(power_supply_temp_to_celsius(36_600), Some(36.6));
        assert_eq!(power_supply_temp_to_celsius(37), Some(37.0));
    }

    #[test]
    fn sensor_parsers_reject_ambiguous_or_out_of_range_data() {
        assert_eq!(parse_gpu_percent("GPU busy 42%"), Some(42.0));
        assert_eq!(parse_gpu_percent("42"), Some(42.0));
        assert_eq!(parse_gpu_percent("busy 30 idle 70"), None);
        assert_eq!(parse_gpu_percent("101"), None);
        assert_eq!(parse_ged_gpu_loading("18 0 82\n"), Some(18.0));
        assert_eq!(parse_ged_gpu_loading("18 80 2\n"), Some(18.0));
        assert_eq!(parse_ged_gpu_loading("busy 18 idle 82\n"), None);
        assert_eq!(parse_refresh_hz("60"), Some(60));
        assert_eq!(parse_refresh_hz("U:1080x2400p-120"), Some(120));
        assert_eq!(parse_refresh_hz("1080x2400"), None);
        assert_eq!(parse_refresh_hz("144Hz"), Some(144));
        assert_eq!(
            parse_touch_report_hz("touch report rate::240HZ\n"),
            Some(240)
        );
        assert_eq!(parse_touch_report_hz("touch report rate::unknown\n"), None);
    }

    #[test]
    fn read_reported_health_and_reject_invalid_units() {
        let dir = std::env::temp_dir().join(format!("kyroo-bms-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        fs::create_dir(dir.join("battery")).unwrap();
        fs::create_dir(dir.join("bms")).unwrap();
        for (name, v) in [
            ("battery/charge_full", "4517000"),
            ("battery/charge_full_design", "4900000"),
            ("bms/soh", "93"),
            ("battery/current_now", "-14000"),
        ] {
            fs::write(dir.join(name), v).unwrap();
        }
        assert_eq!(
            read_battery_stats(&dir),
            [
                None,
                Some(-14000),
                None,
                None,
                Some(4517000),
                Some(4900000),
                Some(93)
            ]
        );
        fs::write(dir.join("bms/soh"), "101").unwrap();
        fs::write(dir.join("battery/charge_full"), "4517").unwrap();
        assert_eq!(read_battery_stats(&dir)[6], None);
        assert_eq!(read_battery_stats(&dir)[4], None);
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn battery_telemetry_accepts_known_nodes_and_rejects_unknown_values() {
        assert_eq!(parse_charge_type(" USB_PD\n"), Some("USB_PD".to_owned()));
        assert_eq!(parse_charge_type("wireless\n"), Some("Wireless".to_owned()));
        assert_eq!(parse_charge_type("charger:malformed"), None);
        assert_eq!(parse_binary_status("0\n"), Some(false));
        assert_eq!(parse_binary_status("1\n"), Some(true));
        assert_eq!(parse_binary_status("2\n"), None);

        let dir = std::env::temp_dir().join(format!("kyroo-controls-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        for subdir in ["usb", "battery", "bms"] {
            fs::create_dir(dir.join(subdir)).unwrap();
        }
        for (name, value) in [
            ("usb/real_type", "USB_PD\n"),
            ("usb/input_suspend", "0\n"),
            ("battery/charge_control_end_threshold", "85\n"),
            ("bms/fastcharge_mode", "1\n"),
        ] {
            fs::write(dir.join(name), value).unwrap();
        }
        assert_eq!(
            sample_battery_controls(&dir),
            BatteryControls {
                charge_type: Some("USB_PD".to_owned()),
                fast_charge: Some(true),
                input_suspended: Some(false),
                charge_control_end_threshold: Some(85),
            }
        );

        fs::write(dir.join("usb/real_type"), "vendor-new-type\n").unwrap();
        fs::write(dir.join("bms/fastcharge_mode"), "2\n").unwrap();
        fs::write(dir.join("usb/input_suspend"), "unknown\n").unwrap();
        fs::write(dir.join("battery/charge_control_end_threshold"), "101\n").unwrap();
        assert_eq!(
            sample_battery_controls(&dir),
            BatteryControls {
                charge_type: None,
                fast_charge: None,
                input_suspended: None,
                charge_control_end_threshold: None,
            }
        );
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn json_escapes_strings_and_emits_missing_values_as_null() {
        let telemetry = Telemetry {
            time_ms: 1_735_000_000_123,
            cpu: None,
            gpu_percent: None,
            gpu_frequency_khz: None,
            touch_report_hz: None,
            battery_temp_c: None,
            cpu_temp_c: None,
            gpu_temp_c: None,
            temperatures: vec![ThermalReading {
                name: "sensor\"\n".to_owned(),
                celsius: 40.26,
            }],
            ram_total_kib: None,
            ram_available_kib: None,
            swap_total_kib: Some(0),
            swap_used_kib: Some(0),
            zram_total_kib: Some(0),
            zram_used_kib: Some(0),
            zram_physical_kib: None,
            zram_algorithm: Some("lz4".to_owned()),
            charging: None,
            charge_type: None,
            fast_charge: None,
            input_suspended: None,
            charge_control_end_threshold: None,
            psi_some_avg10: None,
            psi_full_avg10: None,
            refresh_hz: None,
            brightness_percent: None,
            battery_stats: [None; 7],
        };
        let json = telemetry.to_json();
        assert!(json.starts_with("{\"time\":1735000000123,\"cpu\":null"));
        assert!(json.contains("\"temps\":[[\"sensor\\\"\\n\",40.3]]"));
        assert!(json.contains("\"ramTotal\":null"));
        assert!(json.contains("\"zramTotal\":0"));
        assert!(json.contains("\"zramAlgo\":\"lz4\""));
        assert!(json.contains("\"charging\":null"));
        assert!(json.contains("\"chargeType\":null"));
        assert!(json.contains("\"fastCharge\":null"));
        assert!(json.contains("\"inputSuspended\":null"));
        assert!(json.contains("\"chargeControlEndThreshold\":null"));
        assert!(json.contains("\"psiSomeAvg10\":null"));
        assert!(json.contains("\"psiFullAvg10\":null"));
        assert!(json.ends_with("}"));
    }
}
