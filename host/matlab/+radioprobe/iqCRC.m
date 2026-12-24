function ok = iqCRC(b,expected)
%IQCRC Validate binary IQ blocks without add-on toolboxes.
crc = uint32(4294967295);
for octet = b.'
    crc = bitxor(crc,uint32(octet));
    for bit = 1:8
        lsb = bitand(crc,1);
        crc = bitshift(crc,-1);
        if lsb
            crc = bitxor(crc,uint32(3988292384));
        end
    end
end
ok = double(bitcmp(crc))==expected;
end
