#include <string.h>
#include "u.h"
static const char *const states[] = {"closed", "open", "error"};
void session_login(struct session *s, const struct session *from)
{
    memcpy(s->user, from->user, sizeof *from);
    s->open = true;
    s->state = states[1];
}
static void reply(struct session *s, char c)
{
    if (!queue_put(s->out, c)) {
        s->errors++;
        s->state = states[2];
    }
}
static int step(struct session *s, char c)
{
    switch (c) {
    case '+':
        reply(s, s->user[0]);
        return 1;
    case '?':
        reply(s, s->state[0]);
        return 1;
    case '>':
        if (s->peer == NULL || !s->peer->open)
            goto closed;
        s->peer->sent++;
        reply(s->peer, '<');
        return 2;
    case '.':
        s->open = false;
        s->state = states[0];
        return 0;
    default:
        reply(s, c);
    }
    return 1;
closed:
    s->errors++;
    return -1;
}
int session_run(struct session *s, const char *in, size_t n)
{
    int total = 0;
    char c;
    for (size_t i = 0; i < n; i++)
        if (!queue_put(s->in, in[i]))
            break;
    do {
        if (!queue_get(s->in, &c))
            goto done;
        int rc = step(s, c);
        if (rc < 0)
            continue;
        total += rc;
        s->sent += rc != 0;
    } while (s->open);
done:
    return total;
}
size_t session_flush(struct session *s, char *wire, size_t room)
{
    size_t n = 0;
    while (n < room) {
        if (!queue_get(s->out, &wire[n]))
            break;
        n++;
    }
    if (s->out->used == 0)
        s->out->head = 0;
    if (s->peer && s->peer->errors)
        s->peer->state = states[2];
    return n;
}
int session_check(const struct session *s)
{
    if (s->in->used > s->in->size || s->out->used > s->out->size)
        return -1;
    if (s->peer && s->peer->peer && s->peer->peer != s)
        return -2;
    return s->state[0] == 'o' ? 1 : 0;
}
