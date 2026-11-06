package sender

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"sync"
)

var recipientKeys = map[string]string{}
var recipientKeysLock sync.RWMutex
var recipientKeyFile = "/conf/recipient-token-keys.json"

func loadRecipientKeys() error {
	raw, err := os.ReadFile(recipientKeyFile)
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return err
	}
	keys := map[string]string{}
	if err = json.Unmarshal(raw, &keys); err != nil {
		return errors.New("invalid recipient key storage")
	}
	for _, key := range keys {
		decoded, err := hex.DecodeString(key)
		if err != nil || len(decoded) != 32 {
			return errors.New("invalid recipient signing key")
		}
	}
	recipientKeysLock.Lock()
	recipientKeys = keys
	recipientKeysLock.Unlock()
	return nil
}

func storeRecipientKey(sink, key string) error {
	raw, err := hex.DecodeString(key)
	if err != nil || len(raw) != 32 || sink == "" {
		return errors.New("recipient signing key required")
	}
	recipientKeysLock.Lock()
	defer recipientKeysLock.Unlock()
	if old := recipientKeys[sink]; old != "" {
		if old != key {
			return errors.New("recipient signing key changed")
		}
		return nil
	}
	next := map[string]string{}
	for k, v := range recipientKeys {
		next[k] = v
	}
	next[sink] = key
	data, err := json.Marshal(next)
	if err != nil {
		return err
	}
	if err = atomicFeedbackFile(recipientKeyFile, data); err != nil {
		return err
	}
	recipientKeys = next
	return nil
}

func recipientSigningKey(sink string) string {
	recipientKeysLock.RLock()
	defer recipientKeysLock.RUnlock()
	return recipientKeys[sink]
}
func signedRecipientToken(send, sink, uid, key string) string {
	secret, _ := hex.DecodeString(key)
	signature := hmac.New(sha256.New, secret)
	signature.Write([]byte(send + ":" + sink + ":" + uid))
	return "v1." + sink + "." + uid + "." + hex.EncodeToString(signature.Sum(nil))
}
