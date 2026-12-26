import 'dart:typed_data';

Uint8List syntheticMini() {
    final data = Uint8List(880132);
    final view = ByteData.sublistView(data);
    data.setAll(0,'PMB1'.codeUnits);
    for (var i=0;i<254;i++) {
      view.setUint16(4+i*4,i,Endian.little);
    }
    // Decode token 258 as OK.
    data[4]=79;
    data[6]=75;
    data.setAll(1020,'PHM1'.codeUnits);
    view.setUint32(1024,512,Endian.little);
    // Identity residual layers. Tied embeddings map space -> OK -> EOS.
    for (final id in [32,258,257]) {
      view.setFloat32(1028+4*id,1,Endian.little);
    }
    const base=1028+512*4;
    data[base+128*32]=1;
    data[base+128*258]=2;
    data[base+128*258+1]=2;
    data[base+128*257+1]=6;
    for (var i=1;i<=128;i++) {
      view.setFloat32(data.length-4*i,1,Endian.little);
    }
    return data;
}
