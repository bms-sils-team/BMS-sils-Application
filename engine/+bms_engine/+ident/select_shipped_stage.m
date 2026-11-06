function dec = select_shipped_stage(maps, h1_pass_stages, opts)
%SELECT_SHIPPED_STAGE Rule 3: which identified stage the closed loop uses.
%   dec = bms_engine.ident.select_shipped_stage(maps, h1_pass_stages)
%   dec = bms_engine.ident.select_shipped_stage(maps, ["S3", "S5"], OutFile = "engine/plant/shipped_stage.json")
%
%   maps            struct array (or cell array) of derive_validity_map outputs, one per stage
%                   (fields stage, empty, coverage, map)
%   h1_pass_stages  string array of the stages that meet the acceptance criteria on the
%                   primary hold-out H1 (any order)
%
%   Rule 3 of 2026-11-02 (fixed before any v2 result):
%     - the closed loop uses the stage whose validated map has the largest coverage =
%       sum over validated bins of 0.1 x (c_rate_hi - c_rate_lo); ties (equal to 1e-12) go
%       to the lower stage number
%     - if no stage validates any bin, ship the first stage (lowest number) that meets the
%       criteria on H1, with validity.empty = true (every outcome claim then becomes
%       PLANT_UNVALIDATED)
%     - if, in addition, no stage meets the criteria on H1, dec.stage is "" (nothing can be
%       shipped by this rule; the caller must stop)
%
%   dec: stage, validity_empty (true for the fallback), coverage_by_stage (struct, one field
%   per stage: coverage, 0 for an empty map), n_validated_bins_by_stage, h1_pass_stages,
%   basis (generated text: the shipped stage's coverage and validated bins, the stages tied
%   with it, and the runner-up outside the tie with its coverage, printed with enough decimals
%   to tell the two apart), rule, derived_by. opts.OutFile writes dec as JSON ({stage,
%   coverage_by_stage, rule, ...}). The decision holds no creation time: it depends on the
%   maps and the H1 result only, so the same inputs give the same bytes (engine/plant files
%   are reproducible; the time of a study is in its study.json).

arguments
    maps
    h1_pass_stages string = string.empty(1, 0)
    opts.OutFile (1, 1) string = ""
    opts.TieTolerance (1, 1) double = 1e-12
end

if iscell(maps)
    maps = [maps{:}];
end
maps = maps(:)';
assert(~isempty(maps), "bms_engine:ident:noMaps", "select_shipped_stage: no stage maps given");
names = string({maps.stage});
num = stage_number(names);
cov = zeros(1, numel(maps));
nval = zeros(1, numel(maps));
emp = true(1, numel(maps));
for k = 1:numel(maps)
    emp(k) = logical(maps(k).empty) || isempty(maps(k).map);
    if ~emp(k)
        cov(k) = maps(k).coverage;
        nval(k) = numel(maps(k).map);
    end
end
cov_s = struct();
nval_s = struct();
[~, order] = sort(num);
for k = order
    cov_s.(names(k)) = cov(k);
    nval_s.(names(k)) = nval(k);
end

rule = "rule 3 (2026-11-02): ship the stage whose strict-per-bin v2 map has the largest coverage = sum over validated bins of 0.1 x (c_rate_hi - c_rate_lo), ties to the lower stage number; if no stage validates any bin, ship the first stage that meets the criteria on H1 with validity.empty = true";
h1 = unique(string(h1_pass_stages));
dec = struct("stage", "", "validity_empty", true, "coverage_by_stage", cov_s, "n_validated_bins_by_stage", nval_s, ...
    "h1_pass_stages", h1(:)', "basis", "", "rule", rule, "derived_by", "bms_engine.ident.select_shipped_stage");

cand = find(~emp);
if ~isempty(cand)
    best = max(cov(cand));
    tied = cand(cov(cand) >= best - opts.TieTolerance);
    [~, kk] = min(num(tied));
    win = tied(kk);
    dec.stage = names(win);
    dec.validity_empty = false;
    % the runner-up outside the tie group (if any) and enough decimals to tell the two apart
    rest = setdiff(cand, tied);
    nx = [];
    if ~isempty(rest)
        [~, kn] = max(cov(rest));
        nx = rest(kn);
    end
    fmt = "%." + decimals_apart(cov([win nx])) + "f";
    dec.basis = sprintf("%s has the largest validated coverage, " + fmt + " (%s)", names(win), cov(win), bins_text(nval(win)));
    if numel(tied) > 1
        dec.basis = dec.basis + sprintf("; tied with %s, the lower stage number wins", strjoin(names(setdiff(tied, win)), ", "));
    end
    if ~isempty(nx)
        dec.basis = dec.basis + sprintf("; next %s " + fmt + " (%s), %.2g lower", names(nx), cov(nx), bins_text(nval(nx)), cov(win) - cov(nx));
    elseif numel(tied) == 1
        dec.basis = dec.basis + "; no other stage validates a SOC bin";
    end
else
    h1n = stage_number(h1);
    if isempty(h1)
        dec.basis = "no stage validates any SOC bin and no stage meets the criteria on H1: nothing can be shipped by rule 3";
    else
        [~, kk] = min(h1n);
        dec.stage = h1(kk);
        dec.basis = sprintf("no stage validates any SOC bin; %s is the first stage that meets the criteria on H1 and is shipped with validity.empty = true (outcome claims become PLANT_UNVALIDATED)", h1(kk));
    end
end

if strlength(opts.OutFile) > 0
    folder = fileparts(char(opts.OutFile));
    if ~isempty(folder) && ~isfolder(folder)
        mkdir(folder);
    end
    j = dec;
    j.h1_pass_stages = cellstr(j.h1_pass_stages);
    fid = fopen(opts.OutFile, "w", "n", "UTF-8");
    assert(fid > 0, "cannot write %s", opts.OutFile);
    fwrite(fid, jsonencode(j, "PrettyPrint", true), "char");
    fclose(fid);
end
end


function d = decimals_apart(v)
% fewest decimals (4..15) that print the given coverages as different numbers (4 when they
% already differ there, or when there is only one)
d = 4;
while d < 15 && numel(unique(round(v, d))) < numel(unique(v))
    d = d + 1;
end
end


function t = bins_text(n)
% "1 validated bin", "3 validated bins"
t = sprintf("%d validated bin", n);
if n ~= 1
    t = t + "s";
end
end


function n = stage_number(names)
n = zeros(1, numel(names));
for k = 1:numel(names)
    n(k) = str2double(extractAfter(names(k), 1));
    assert(~isnan(n(k)), "bms_engine:ident:stageName", "select_shipped_stage: stage name %s is not S<number>", names(k));
end
end
