package sender

type Event struct {
	EventID    string `json:"j,omitempty"`
	GateID     string `json:"g,omitempty"`
	Type       string `json:"t,omitempty"`
	UID        string `json:"u,omitempty"`
	Email      string `json:"e,omitempty"`
	CampID     string `json:"c,omitempty"`
	SettingsID string `json:"s,omitempty"`
	SinkID     string `json:"k,omitempty"`
	LinkID     string `json:"l,omitempty"`
	IP         string `json:"i,omitempty"`
	Timestamp  int32  `json:"ts,omitempty"`
	Domain     string `json:"d,omitempty"`
	Msg        string `json:"m,omitempty"`
	ClientIP   string `json:"p,omitempty"`
	UserAgent  string `json:"a,omitempty"`
	Count      int    `json:"n,omitempty"`
}

type EventMsg struct {
	Format     int     `json:"format"`
	BatchID    string  `json:"batch_id"`
	AccessKey  string  `json:"accesskey"`
	Events     []Event `json:"events"`
	StatEvents []Event `json:"statevents"`
}

const eventFile string = "/conf/savedEvents.json"
const eventFileTmp string = "/conf/savedEvents.json.tmp"
