function export_refs(out_dir, varargin)
%EXPORT_REFS Reference data of the Python closed-loop engine (bms_core/pyengine) from MATLAB.
%   export_refs(out_dir, job1, job2, ...) writes, per job file, <run id>.json into out_dir (the run id is the name of
%   the folder of the job file):
%     tgrid   the tick grid of bms_engine.run_job, (0:ts:stop_time_s)', every value with 17 significant digits
%     noise   {<signal>: values} for every noise fault of the job: sigma * randn over the tick grid after
%             rng(seed, "twister"), exactly as bms_engine.run_job draws it (the sequence numpy cannot reproduce)
%   Nothing is simulated; no bms_engine function is called. Run with R2026a from the root of the working tree.
if ~isfolder(out_dir)
    mkdir(out_dir);
end
for k = 1:numel(varargin)
    file = string(varargin{k});
    job = jsondecode(fileread(file));
    [~, run_id] = fileparts(fileparts(file));
    ts = job.stimulus.ts_s;
    tgrid = (0:ts:job.stimulus.stop_time_s)';
    parts = strings(0, 1);
    parts(end + 1) = """tgrid"": " + numbers(tgrid);
    faults = [];
    if isfield(job, "faults") && ~isempty(job.faults)
        faults = job.faults;
        if iscell(faults)
            faults = [faults{:}];
        end
    end
    noise = strings(0, 1);
    for f = 1:numel(faults)
        fl = faults(f);
        if string(fl.type) ~= "noise"
            continue
        end
        seed = 0;
        if isfield(fl, "seed")
            seed = fl.seed;
        end
        rng(seed, "twister");
        x = fl.sigma * randn(size(tgrid));
        noise(end + 1) = """" + string(fl.signal) + """: " + numbers(x);
    end
    parts(end + 1) = """noise"": {" + strjoin(noise, ", ") + "}";
    text = "{" + strjoin(parts, ", ") + "}";
    fid = fopen(fullfile(out_dir, run_id + ".json"), "w", "n", "UTF-8");
    fwrite(fid, text, "char");
    fclose(fid);
    fprintf("[export_refs] %s: %d ticks, %d noise sequence(s)\n", run_id, numel(tgrid), numel(noise));
end
end


function s = numbers(x)
s = "[" + strjoin(compose("%.17g", x(:)'), ", ") + "]";
end
