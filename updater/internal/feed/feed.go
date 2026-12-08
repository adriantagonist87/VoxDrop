// Package feed defines the signed, platform-specific VoxDrop release index.
package feed

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"strconv"
	"strings"
)

const Asset = "VoxDrop-update-v1.json"
const Releases = "https://github.com/adriantagonist87/VoxDrop/releases/"
const MaxFeed = 64 * 1024
const MaxPackage int64 = 6 * 1024 * 1024 * 1024

type Package struct {
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

type Release struct {
	Version  string             `json:"version"`
	Packages map[string]Package `json:"packages"`
}

type Envelope struct {
	Payload   []byte `json:"payload"`
	Signature []byte `json:"signature"`
}

var versionPattern = regexp.MustCompile(`^(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$`)

func Version(value string) ([3]int, error) {
	var number [3]int
	if !versionPattern.MatchString(value) {
		return number, fmt.Errorf("Ungültige Stable-Version %q", value)
	}
	for i, part := range strings.Split(value, ".") {
		number[i], _ = strconv.Atoi(part)
	}
	return number, nil
}

func Newer(candidate, current string) (bool, error) {
	a, err := Version(candidate)
	if err != nil {
		return false, err
	}
	b, err := Version(current)
	if err != nil {
		return false, err
	}
	for i := range a {
		if a[i] != b[i] {
			return a[i] > b[i], nil
		}
	}
	return false, nil
}

func Filename(version, platform string) (string, error) {
	if _, err := Version(version); err != nil {
		return "", err
	}
	switch platform {
	case "darwin-arm64":
		return "VoxDrop-" + version + "-macOS-arm64-update.zip", nil
	case "windows-amd64":
		return "VoxDrop-" + version + "-Windows-x64.zip", nil
	default:
		return "", errors.New("Für diese Plattform gibt es kein Update")
	}
}

func PackageURL(version, platform string) (string, error) {
	name, err := Filename(version, platform)
	if err != nil {
		return "", err
	}
	return Releases + "download/v" + version + "/" + name, nil
}

func Verify(data []byte, publicKey ed25519.PublicKey) (Release, error) {
	var envelope Envelope
	var release Release
	if len(data) > MaxFeed || json.Unmarshal(data, &envelope) != nil ||
		len(publicKey) != ed25519.PublicKeySize ||
		!ed25519.Verify(publicKey, envelope.Payload, envelope.Signature) {
		return release, errors.New("Die Signatur der Update-Informationen ist ungültig")
	}
	if err := json.Unmarshal(envelope.Payload, &release); err != nil {
		return release, err
	}
	if _, err := Version(release.Version); err != nil {
		return release, err
	}
	for platform, entry := range release.Packages {
		if _, err := Filename(release.Version, platform); err != nil {
			return release, err
		}
		hash, err := hex.DecodeString(entry.SHA256)
		if err != nil || len(hash) != sha256.Size || entry.Size < 1 || entry.Size > MaxPackage {
			return release, errors.New("Die Größe oder Prüfsumme des Update-Pakets ist ungültig")
		}
	}
	return release, nil
}

func VerifyPackage(source io.Reader, destination io.Writer, entry Package) error {
	hash := sha256.New()
	size, err := io.Copy(io.MultiWriter(destination, hash), io.LimitReader(source, entry.Size+1))
	if err != nil {
		return err
	}
	if size != entry.Size || !strings.EqualFold(hex.EncodeToString(hash.Sum(nil)), entry.SHA256) {
		return errors.New("Das Update-Paket stimmt nicht mit der signierten Prüfsumme überein")
	}
	return nil
}
