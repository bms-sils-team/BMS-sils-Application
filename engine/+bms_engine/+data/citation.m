function s = citation(record, role)
%CITATION Full data citation of a Zenodo record used by the engine.
%   s = bms_engine.data.citation("7235858")
%   s = bms_engine.data.citation("23627601", "Oxford Brookes hold-outs H13-H27")
%
%   Format: Authors (year). Title [data set]. Zenodo. https://doi.org/10.5281/zenodo.<id>.
%   Licence CC BY 4.0 (<role>).   (without a role: "... Licence CC BY 4.0.")
%   Titles are the exact Zenodo record titles; the author lists are the complete creator
%   lists of the records (initials as given there, e.g. "Offer, Gregory J" on 7235858 but
%   "Offer, Gregory" on 10637534), read from https://zenodo.org/api/records/<id> on
%   2026-11-02 (reports/zenodo_survey_2026-10-31.json keeps at most four creators per record).
%   Every record is licensed CC BY 4.0 on Zenodo. Zenodo files record 23627601 as resource
%   type "Software" (the archive holds code and data); only its measured data is used here.
%
%   record  "7235858" | "10637534" | "23627601" | "4032561" (string or number)
%   role    optional text: what the data is used for

arguments
    record
    role (1, 1) string = ""
end

id = string(record);
switch id
    case "7235858"
        a = "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y.";
        y = 2022;
        t = "Data from: ""Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes""";
    case "10637534"
        a = "Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y.";
        y = 2024;
        t = "Data from: ""Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells""";
    case "23627601"
        a = "Mori F.S.M., Costa A.G., Morrey D., Collier G.";
        y = 2026;
        t = "Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte";
    case "4032561"
        a = "Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E.";
        y = 2020;
        t = "Experimental data for ""Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models""";
    otherwise
        error("bms_engine:data:citation", "citation: unknown Zenodo record %s", id);
end
s = sprintf("%s (%d). %s [data set]. Zenodo. https://doi.org/10.5281/zenodo.%s. Licence CC BY 4.0", a, y, t, id);
if strlength(role) > 0
    s = s + " (" + role + ").";
else
    s = s + ".";
end
end
