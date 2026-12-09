package xberg

import "encoding/json"

// MarshalJSON omits an unset provider key while preserving the published
// ApiKey field type and tag. Enterprise self-hosted providers accept omission.
func (config LlmConfig) MarshalJSON() ([]byte, error) {
	type wireConfig LlmConfig
	return json.Marshal(struct {
		wireConfig
		ApiKey string `json:"api_key,omitempty"`
	}{
		wireConfig: wireConfig(config),
		ApiKey:     config.ApiKey,
	})
}
