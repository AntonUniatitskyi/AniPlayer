package main

type MemberInfo struct {
	UserID   string `json:"user_id"`
	Username string `json:"username"`
}

type Message struct {
	Type    string       `json:"type"`
	Room    string       `json:"room,omitempty"`
	Text    string       `json:"text,omitempty"`
	Token   string       `json:"token,omitempty"`
	HostID  string       `json:"host_id,omitempty"`
	Members []MemberInfo `json:"members,omitempty"`
}
