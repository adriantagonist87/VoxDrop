// sign-release generates a local Ed25519 key or signs a complete VoxDrop release.
package main

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"

	"voxdrop/updater/internal/feed"
)

func run(args []string) error {
	if len(args) == 2 && args[0] == "generate" {
		publicKey, privateKey, err := ed25519.GenerateKey(nil)
		if err != nil {
			return err
		}
		file, err := os.OpenFile(args[1], os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if err != nil {
			return err
		}
		_, writeErr := file.Write(privateKey.Seed())
		closeErr := file.Close()
		if writeErr != nil {
			return writeErr
		}
		if closeErr != nil {
			return closeErr
		}
		fmt.Println(hex.EncodeToString(publicKey))
		return nil
	}
	if len(args) != 4 {
		return fmt.Errorf("Aufruf: sign-release generate SCHLÜSSEL oder sign-release SCHLÜSSEL VERSION PAKETORDNER AUSGABE")
	}
	key, version, directory, output := args[0], args[1], args[2], args[3]
	seed, err := os.ReadFile(key)
	if err != nil {
		return err
	}
	if len(seed) != ed25519.SeedSize {
		return fmt.Errorf("Ungültiger Signaturschlüssel")
	}
	release := feed.Release{Version: version, Packages: map[string]feed.Package{}}
	for _, platform := range []string{"darwin-arm64", "windows-amd64"} {
		name, err := feed.Filename(version, platform)
		if err != nil {
			return err
		}
		file, err := os.Open(filepath.Join(directory, name))
		if err != nil {
			return err
		}
		hash := sha256.New()
		size, err := io.Copy(hash, file)
		file.Close()
		if err != nil {
			return err
		}
		release.Packages[platform] = feed.Package{Size: size, SHA256: hex.EncodeToString(hash.Sum(nil))}
	}
	payload, err := json.Marshal(release)
	if err != nil {
		return err
	}
	privateKey := ed25519.NewKeyFromSeed(seed)
	data, err := json.Marshal(feed.Envelope{Payload: payload, Signature: ed25519.Sign(privateKey, payload)})
	if err != nil {
		return err
	}
	if _, err = feed.Verify(data, privateKey.Public().(ed25519.PublicKey)); err != nil {
		return err
	}
	return os.WriteFile(output, data, 0644)
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
