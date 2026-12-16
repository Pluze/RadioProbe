// Optional, short-lived local peripheral to verify a read without a medical sensor.
import Foundation
import CoreBluetooth

final class Fixture: NSObject, CBPeripheralManagerDelegate {
    let service = CBUUID(string: "5B67A930-67BE-44A5-925E-E76B3331ED01")
    let value = CBUUID(string: "5B67A930-67BE-44A5-925E-E76B3331ED02")
    var manager: CBPeripheralManager!
    func start() {
        manager = CBPeripheralManager(delegate: self, queue: nil)
        DispatchQueue.main.asyncAfter(deadline: .now()+50) { self.finish() }
    }
    func finish() {
        manager.stopAdvertising()
        manager.removeAllServices()
        print("Stopped")
        exit(0)
    }
    func peripheralManagerDidUpdateState(_ peripheral: CBPeripheralManager) {
        if peripheral.state == .unauthorized || peripheral.state == .poweredOff { exit(2) }
        guard peripheral.state == .poweredOn else {return}
        let s = CBMutableService(type: service, primary: true)
        s.characteristics = [CBMutableCharacteristic(type: value, properties: .read, value: nil, permissions: .readable)]
        peripheral.add(s)
    }
    func peripheralManager(_ peripheral: CBPeripheralManager, didAdd service: CBService, error: Error?) {
        guard error == nil else { print(error!); exit(3) }
        peripheral.startAdvertising([CBAdvertisementDataServiceUUIDsKey: [self.service], CBAdvertisementDataLocalNameKey: "RPTest"])
    }
    func peripheralManagerDidStartAdvertising(_ peripheral: CBPeripheralManager, error: Error?) {
        guard error == nil else { print(error!); exit(4) }
        print("Ready")
    }
    func peripheralManager(_ peripheral: CBPeripheralManager, didReceiveRead request: CBATTRequest) {
        let data = Data("RadioProbe-OK".utf8)
        guard request.characteristic.uuid == value, request.offset <= data.count else {
            peripheral.respond(to: request, withResult: .invalidOffset)
            return
        }
        request.value = data.dropFirst(request.offset)
        peripheral.respond(to: request, withResult: .success)
        print("Read served")
        DispatchQueue.main.asyncAfter(deadline: .now()+2) { self.finish() }
    }
}
setbuf(stdout,nil)
let fixture = Fixture()
fixture.start()
RunLoop.main.run()
