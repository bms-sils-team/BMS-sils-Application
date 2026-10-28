function cov = merge_coverage(cvt_files, out_dir, source_names)
%MERGE_COVERAGE Union of Simulink Coverage results (.cvt) of several Tier B runs.
%   cov = bms_engine.merge_coverage({"runs/RUN-1/coverage/coverage.cvt", ...}, "reports/coverage", {"bms_protection_v2.c"})
%
%   Writes coverage_union.json (per source file: executed/total for statement, decision,
%   condition, MCDC) and a cvhtml report into out_dir. The union is the cvdata sum, i.e.
%   an objective was covered if any run covered it.

cvt_files = string(cvt_files(:)');
source_names = string(source_names(:)');
if ~isfolder(out_dir)
    mkdir(out_dir);
end
cov = struct("status", "error", "runs", cvt_files, "files", struct([]));
try
    % cvload: FIRST output = cvtest descriptors, SECOND = cvdata objects. Sum per coverage
    % unit (model / custom-code file), then regroup, because cvdata of different units
    % cannot be added together.
    sums = {};
    for k = 1:numel(cvt_files)
        [~, loaded] = cvload(char(cvt_files(k)));
        if ~iscell(loaded)
            loaded = {loaded};
        end
        for j = 1:numel(loaded)
            d = loaded{j};
            if isa(d, "cv.cvdatagroup")
                names = d.allNames;
                for n = 1:numel(names)
                    sums = add_unit(sums, d.get(names{n}));
                end
            else
                sums = add_unit(sums, d);
            end
        end
    end
    objs = sums;
    if isempty(objs)
        total = [];
    elseif numel(objs) == 1
        total = objs{1};
    else
        total = cv.cvdatagroup(objs{:});
    end
    assert(~isempty(total), "no coverage data loaded");
    % cvhtml needs the models behind the coverage data to be open
    repo = bms_engine.repo_root();
    addpath(char(fullfile(repo, "engine", "harness", "lib")));
    libs = dir(fullfile(repo, "engine", "harness", "lib", "*_lib.slx"));
    for L = libs'
        load_system(fullfile(L.folder, L.name));
    end
    mdls = dir(fullfile(repo, "engine", "harness", "bms_harness_*.slx"));
    for M = mdls'
        load_system(fullfile(M.folder, M.name));
    end
    files = struct([]);
    for s = source_names
        f = struct("file", s);
        f.statement = pair(executioninfo(total, char(s)));
        f.decision = pair(decisioninfo(total, char(s)));
        f.condition = pair(conditioninfo(total, char(s)));
        f.mcdc = pair(mcdcinfo(total, char(s)));
        files = [files, f]; %#ok<AGROW>
    end
    cov.files = files;
    % the numbers above are the evidence; the HTML/.cvt are best effort (cvhtml of merged
    % custom-code data needs the originating model instance and may refuse)
    try
        cvsave(char(fullfile(out_dir, "coverage_union")), total);
        cov.cvt = "coverage_union.cvt";
    catch serr
        cov.cvt_error = string(serr.message);
    end
    try
        cvhtml(char(fullfile(out_dir, "coverage_union")), total, "-sRT=0");
        cov.html = "coverage_union.html";
    catch herr
        cov.html_error = string(herr.message);
    end
    cov.n_runs = numel(cvt_files);
    cov.created_utc = string(datetime("now", "TimeZone", "UTC", "Format", "yyyy-MM-dd'T'HH:mm:ss'Z'"));
    cov.status = "ok";
catch err
    cov.status = "error";
    cov.error = string(err.message);
    cov.report = string(getReport(err, "extended", "hyperlinks", "off"));
end
fid = fopen(fullfile(out_dir, "coverage_union.json"), "w", "n", "UTF-8");
fwrite(fid, jsonencode(cov, "PrettyPrint", true), "char");
fclose(fid);
if cov.status == "ok"
    fprintf("[bms_engine] coverage union of %d run(s) -> %s\n", numel(cvt_files), out_dir);
else
    fprintf(2, "[bms_engine] merge_coverage FAILED: %s\n", cov.error);
end
end


function sums = add_unit(sums, d)
% Add d to the accumulator of its coverage unit (same model / custom-code file). cvdata of
% different units cannot be added, so try each accumulator and keep d as a new unit if
% none accepts it.
for i = 1:numel(sums)
    try
        sums{i} = sums{i} + d;
        return
    catch
        % different unit: try the next accumulator
    end
end
sums{end + 1} = d; %#ok<AGROW>
end


function p = pair(info)
if isempty(info)
    p = struct("executed", [], "total", []);
else
    p = struct("executed", info(1), "total", info(2));
end
end
