function out = oxford2026_extract(zip_file, dest_dir, opts)
%OXFORD2026_EXTRACT Extract only the LG M50 laboratory DATA members of Battery_Digital_Twin.zip.
%   out = bms_engine.data.oxford2026_extract(zip_file)
%   out = bms_engine.data.oxford2026_extract(zip_file, dest_dir)
%
%   zip_file  path of Battery_Digital_Twin.zip (Zenodo 23627601, Mori et al. 2026)
%   dest_dir  folder that receives the members at their in-archive paths (default: the folder
%             of the archive, i.e. "next to the archive" as the data-root rules require)
%   opts.Prefix      in-archive prefix (default "Battery_Digital_Twin/data/laboratory/lg_m50/")
%   opts.Extensions  allowed member extensions (default [".csv" ".json" ".txt"]); anything else
%                    under the prefix is skipped, so no code or UI file is ever written
%
%   Members that already exist with the archive size and CRC-32 are left untouched; the raw
%   archive is only read. The frontend copy (Battery_Digital_Twin/frontend/public/data/...)
%   is NOT extracted. out: n_extracted, n_present, n_skipped, bytes, members (string column),
%   dest_dir.

arguments
    zip_file (1, 1) string
    dest_dir (1, 1) string = ""
    opts.Prefix (1, 1) string = "Battery_Digital_Twin/data/laboratory/lg_m50/"
    opts.Extensions (1, :) string = [".csv", ".json", ".txt"]
end

assert(isfile(zip_file), "bms_engine:data:noArchive", "oxford2026_extract: archive not found: %s", zip_file);
if strlength(dest_dir) == 0
    dest_dir = string(fileparts(char(zip_file)));
end
z = java.util.zip.ZipFile(java.io.File(char(zip_file)));
cleanup = onCleanup(@() z.close());
entries = z.entries();
out = struct("n_extracted", 0, "n_present", 0, "n_skipped", 0, "bytes", 0, "members", strings(0, 1), "dest_dir", dest_dir);
while entries.hasMoreElements()
    e = entries.nextElement();
    name = strrep(string(e.getName()), "\", "/");
    if ~startsWith(name, opts.Prefix) || endsWith(name, "/") || e.isDirectory()
        continue
    end
    [~, ~, ext] = fileparts(char(name));
    if ~ismember(lower(string(ext)), opts.Extensions)
        out.n_skipped = out.n_skipped + 1;
        continue
    end
    parts = split(name, "/");
    assert(~any(parts == ".."), "bms_engine:data:unsafeMember", "oxford2026_extract: unsafe member path %s", name);
    target = fullfile(dest_dir, name);
    size_b = double(e.getSize());
    crc = double(e.getCrc());
    if isfile(target)
        d = dir(target);
        if d.bytes == size_b && file_crc32(target) == crc
            out.n_present = out.n_present + 1;
            out.bytes = out.bytes + size_b;
            out.members(end + 1, 1) = name;
            continue
        end
    end
    folder = fileparts(char(target));
    if ~isfolder(folder)
        mkdir(folder);
    end
    in = z.getInputStream(e);
    org.apache.commons.io.FileUtils.copyInputStreamToFile(in, java.io.File(char(target)));
    in.close();
    assert(file_crc32(target) == crc, "bms_engine:data:crc", "oxford2026_extract: CRC mismatch after extracting %s", name);
    out.n_extracted = out.n_extracted + 1;
    out.bytes = out.bytes + size_b;
    out.members(end + 1, 1) = name;
end
end


function c = file_crc32(file)
crc = java.util.zip.CRC32();
fid = fopen(file, "r");
bytes = fread(fid, Inf, "*int8");
fclose(fid);
crc.update(bytes);
c = double(crc.getValue());
end
