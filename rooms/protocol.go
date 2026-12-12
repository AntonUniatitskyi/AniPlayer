package main

type Message struct {
	Type  string `json:"type"`
	Text  string `json:"text,omitempty"`
	Token string `json:"token,omitempty"`
}
