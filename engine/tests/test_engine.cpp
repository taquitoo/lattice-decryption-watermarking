#include "engine.hpp"
#include <cassert>
#include <iostream>
#include <vector>

using namespace lbcrypto;
using ldw::CryptoEngine;
using ldw::PKEConfig;
using ldw::UserSecretKey;

int main() {
  std::cout << "=================================================="
            << std::endl;
  std::cout << "       CryptoEngine Verification & Test Run       "
            << std::endl;
  std::cout << "=================================================="
            << std::endl;

  // 1. Initialize Engine with default parameters
  PKEConfig config;
  // Using a smaller N for fast test execution (e.g., N = 2048 or 4096)
  config.N = 2048;
  config.M = 2 * config.N;
  config.numTowers = 1;
  config.bitSize = 58;
  config.base = 1024;
  config.sigma = 3.19;
  // Key-path regime (Eq 4): Delta must dwarf the user noise <e1, g_i> (~1e10 at
  // N=2048) so rounding recovers pt exactly
  config.scale = 1e12;

  std::cout << "[+] Initializing CryptoEngine (N = " << config.N
            << ", q = " << config.bitSize << "-bit prime)..." << std::endl;
  CryptoEngine engine(config);

  // 2. Execute Setup (Generates pk = (a, b) and msk = (s, T))
  std::cout << "[+] Executing Setup()..." << std::endl;
  auto [pk, msk] = engine.Setup();

  std::cout << "    - Public matrix 'a' dimensions: " << pk.a.GetRows() << " x "
            << pk.a.GetCols() << std::endl;

  // 3. Execute UserKeyGen for User 1
  std::cout << "[+] Provisioning User Key (UserKeyGen)..." << std::endl;
  UserSecretKey usk1 = engine.UserKeyGen(pk, msk);
  std::cout << "    - User secret key 's_1' length: " << usk1.s_i.GetRows()
            << std::endl;

  // 4. Construct a Test Plaintext Polynomial pt(X) = 42 + 7*X + 100*X^2
  auto ringParams = engine.GetRingParams();
  DCRTPoly pt(ringParams, Format::COEFFICIENT, true);

  // Set test coefficients
  for (size_t tower = 0; tower < pt.GetNumOfElements(); ++tower) {
    NativePoly nativePoly = pt.GetElementAtIndex(tower);
    nativePoly[0] = 42;
    nativePoly[1] = 7;
    nativePoly[2] = 100;
    pt.SetElementAtIndex(tower, nativePoly);
  }

  std::cout << "[+] Created Test Plaintext: pt[0]=42, pt[1]=7, pt[2]=100"
            << std::endl;

  // 5. Encrypt the Plaintext
  std::cout << "[+] Encrypting Plaintext..." << std::endl;
  ldw::Ciphertext ct = engine.Encrypt(pk, pt);

  // 6. Decrypt with User 1's Personalized Secret Key
  std::cout << "[+] Decrypting Ciphertext with User 1 Secret Key..."
            << std::endl;
  DCRTPoly decryptedPt = engine.Decrypt(usk1, ct);

  // 7. Verify Results
  std::cout << "[+] Inspection of Decrypted Polynomial Coefficients:"
            << std::endl;
  bool success = true;
  for (size_t tower = 0; tower < decryptedPt.GetNumOfElements(); ++tower) {
    NativePoly nativePoly = decryptedPt.GetElementAtIndex(tower);

    uint64_t c0 = nativePoly[0].ConvertToInt();
    uint64_t c1 = nativePoly[1].ConvertToInt();
    uint64_t c2 = nativePoly[2].ConvertToInt();

    std::cout << "    - Coefficient 0: " << c0 << " (Expected: 42)"
              << std::endl;
    std::cout << "    - Coefficient 1: " << c1 << " (Expected: 7)" << std::endl;
    std::cout << "    - Coefficient 2: " << c2 << " (Expected: 100)"
              << std::endl;

    if (c0 != 42 || c1 != 7 || c2 != 100) {
      success = false;
    }
  }

  if (success) {
    std::cout << "\n[SUCCESS] Engine test passed successfully! Ciphertext "
                 "correctly decrypted."
              << std::endl;
    return 0;
  } else {
    std::cerr
        << "\n[FAILURE] Decrypted coefficients do not match original plaintext!"
        << std::endl;
    return 1;
  }
}
