package main

import "log"

type eventKind int

const (
	eventJoin eventKind = iota
	eventLeave
	eventMessage
)

type roomEvent struct {
	kind   eventKind
	client *Client
	msg    Message
}

// Room принадлежит одной горутине (run). Все поля, кроме refs, трогает только она.
// refs меняется только под server.mu.
type Room struct {
	id        string
	clients   map[string]*Client // userID -> соединение
	joinOrder []string           // userID в порядке входа; всегда те же ключи, что в clients
	hostID    string
	events    chan roomEvent
	stop      chan struct{}
	refs      int
}

func newRoom(id string) *Room {
	return &Room{
		id:      id,
		clients: make(map[string]*Client),
		events:  make(chan roomEvent, 64),
		stop:    make(chan struct{}),
	}
}

func (r *Room) run() {
	log.Printf("room %q started", r.id)
	defer log.Printf("room %q stopped", r.id)

	for {
		select {
		case ev := <-r.events:
			switch ev.kind {
			case eventJoin:
				r.handleJoin(ev.client)
			case eventLeave:
				r.handleLeave(ev.client)
			case eventMessage:
				// TODO: play / pause / seek / set_episode
				_ = ev
			}
		case <-r.stop:
			return
		}
	}
}

func (r *Room) handleJoin(c *Client) {
	old, replaced := r.clients[c.userID]
	if replaced && old != c {
		// Тот же пользователь, новое соединение (вторая вкладка, перезагрузка).
		// Подменяем соединение на месте: хост и место в очереди не меняются.
		old.trySend(Message{Type: "error", Text: "connected from another tab"})
		old.close()
	}

	r.clients[c.userID] = c
	if !replaced {
		r.joinOrder = append(r.joinOrder, c.userID)
	}
	if r.hostID == "" {
		r.hostID = c.userID
	}

	if !c.trySend(r.stateMsg("snapshot")) {
		// Клиент уже отвалился: убираем его как обычного вышедшего.
		c.close()
		r.detachClient(c.userID)
		if len(r.clients) > 0 {
			r.broadcast("", r.stateMsg("members"))
		}
		return
	}

	// Если просто заменили соединение, состав комнаты не изменился.
	if !replaced {
		r.broadcast(c.userID, r.stateMsg("members"))
	}
}

func (r *Room) handleLeave(c *Client) {
	cur, ok := r.clients[c.userID]
	if !ok || cur != c {
		// Это уже вытесненное старое соединение: комната о нём забыла.
		return
	}

	r.detachClient(c.userID)

	if len(r.clients) > 0 {
		r.broadcast("", r.stateMsg("members"))
	}
}

// broadcast шлёт сообщение всем, кроме skipUserID. Тех, кому не удалось
// отправить (очередь переполнена), отключает и после этого рассылает
// остальным актуальный список.
func (r *Room) broadcast(skipUserID string, msg Message) {
	kicked := false
	for id, client := range r.clients {
		if id == skipUserID {
			continue
		}
		if !client.trySend(msg) {
			client.close()
			r.detachClient(id)
			kicked = true
		}
	}

	if kicked && len(r.clients) > 0 {
		r.broadcast("", r.stateMsg("members"))
	}
}

// detachClient убирает пользователя и, если он был хостом, отдаёт хоста
// самому раннему из оставшихся.
func (r *Room) detachClient(userID string) {
	delete(r.clients, userID)

	for i, id := range r.joinOrder {
		if id == userID {
			r.joinOrder = append(r.joinOrder[:i], r.joinOrder[i+1:]...)
			break
		}
	}

	if r.hostID == userID {
		r.hostID = ""
		if len(r.joinOrder) > 0 {
			r.hostID = r.joinOrder[0]
		}
	}
}

func (r *Room) stateMsg(kind string) Message {
	return Message{
		Type:    kind,
		Room:    r.id,
		HostID:  r.hostID,
		Members: r.memberList(),
	}
}

func (r *Room) memberList() []MemberInfo {
	list := make([]MemberInfo, 0, len(r.joinOrder))
	for _, id := range r.joinOrder {
		if c, ok := r.clients[id]; ok {
			list = append(list, MemberInfo{UserID: c.userID, Username: c.username})
		}
	}
	return list
}
