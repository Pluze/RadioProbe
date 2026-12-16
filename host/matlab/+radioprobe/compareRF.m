function row = compareRF(base,current)
% Flag median shifts or changes of at least eight threshold crossings.
row = current;
row.delta_db = current.median_dbm - base.median_dbm;
row.delta_hits = current.hits - base.hits;
row.changed_channels = 10 + find(abs(row.delta_db) >= 10 | abs(row.delta_hits) >= 8);
end
