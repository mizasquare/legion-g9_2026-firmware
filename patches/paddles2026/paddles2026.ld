SECTIONS {
  .pb    0x1e1d1ea : { *(.pb) }
  .ph    0x1e1d2aa : { *(.ph) }
  .desc  0x1e324d5 : { *(.desc) }
  .pcave 0x1e1a3f2 : { *(.pcave) }
  .mrec  0x1e1a1ea : { *(.mrec) }
}
