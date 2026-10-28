function h = sha256_files(files)
%SHA256_FILES Combined SHA-256 (hex) of the given files, in the given order.
files = string(files(:)');
md = java.security.MessageDigest.getInstance("SHA-256");
for f = files
    fid = fopen(f, "r");
    assert(fid > 0, "cannot read %s", f);
    bytes = fread(fid, inf, "uint8=>uint8");
    fclose(fid);
    md.update(bytes);
end
h = string(lower(reshape(dec2hex(typecast(md.digest(), "uint8"))', 1, [])));
end
