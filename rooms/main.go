package main

import (
	"encoding/json"
	"log"
	"net/http"

	"github.com/coder/websocket"
	"github.com/coder/websocket/wsjson"
)

func wsHandler(w http.ResponseWriter, r *http.Request) {
	c, err := websocket.Accept(w, r, &websocket.AcceptOptions{
		OriginPatterns: []string{"localhost:*"},
	})
	if err != nil {
		return
	}
	defer c.CloseNow()

	for {
		var msg Message

		_, data, err := c.Read(r.Context())
		if err != nil {
			if websocket.CloseStatus(err) == -1 {
				log.Printf("read error: %v", err)
			}
			return
		}

		if err = json.Unmarshal(data, &msg); err != nil {
			if writeErr := wsjson.Write(r.Context(), c, Message{Type: "error", Text: "invalid json"}); writeErr != nil {
				return
			}
			continue
		}

		switch msg.Type {
		case "ping":
			err = wsjson.Write(r.Context(), c, Message{Type: "pong"})
		case "echo":
			err = wsjson.Write(r.Context(), c, Message{Type: "echo", Text: msg.Text})
		default:
			err = wsjson.Write(r.Context(), c, Message{Type: "error", Text: "unknown type"})
		}

		if err != nil {
			return
		}
	}

}

func main() {
	http.HandleFunc("/ws/", wsHandler)
	err := http.ListenAndServe(":8081", nil)
	if err != nil {
		log.Fatal(err)
	}
}
