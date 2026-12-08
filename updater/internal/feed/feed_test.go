package feed

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"strings"
	"testing"
)

func TestVerifiedReleaseAndTampering(t *testing.T) {
	public, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	digest := sha256.Sum256([]byte("package"))
	original := Release{
		Version: "1.10.0",
		Packages: map[string]Package{
			"windows-amd64": {Size: 7, SHA256: hex.EncodeToString(digest[:])},
		},
	}
	payload, _ := json.Marshal(original)
	envelope := Envelope{payload, ed25519.Sign(private, payload)}
	raw, _ := json.Marshal(envelope)
	read, err := Verify(raw, public)
	if err != nil || read.Version != original.Version {
		t.Fatalf("valid release was rejected: %v", err)
	}
	if ok, err := Newer(read.Version, "1.8.0"); !ok || err != nil {
		t.Fatalf("1.10.0 must be newer than 1.8.0: %v", err)
	}
	for _, current := range []string{"1.10.0", "2.0.0"} {
		if ok, err := Newer(read.Version, current); ok || err != nil {
			t.Fatalf("%s cannot be updated to 1.10.0", current)
		}
	}
	envelope.Payload[0] ^= 1
	raw, _ = json.Marshal(envelope)
	if _, err := Verify(raw, public); err == nil {
		t.Fatal("tampered manifest accepted")
	}

	entry := original.Packages["windows-amd64"]
	if err := VerifyPackage(strings.NewReader("package"), io.Discard, entry); err != nil {
		t.Fatal(err)
	}
	for _, invalid := range []string{"packag", "packages", "tamper!"} {
		if err := VerifyPackage(strings.NewReader(invalid), io.Discard, entry); err == nil {
			t.Fatalf("changed package %q accepted", invalid)
		}
	}
}
