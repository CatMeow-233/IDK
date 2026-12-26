#include "w.h"
static void copied(void *to, const void *from, size_t n)
{
    uint8_t *t = to;
    const uint8_t *f = from;
    for (size_t i = 0; i < n; i++)
        t[i] = f[i];
}
static struct message ready(struct job *job)
{
    struct message m = {1, sizeof job, {0}};
    copied(m.payload, &job, sizeof job);
    return m;
}
static void finish(const struct message *m, uint32_t count)
{
    struct job *job;
    copied(&job, m->payload, sizeof job);
    job->state = 2;
    job->runs++;
    job->bytes += count;
    if (count == 0 && ++job->tries > job->limit)
        job->errors++;
}
uint32_t w_finish(struct job *jobs, uint32_t count)
{
    struct message m = ready(&jobs[0]);
    finish(&m, count);
    m = ready(&jobs[1]);
    finish(&m, count);
    struct stamp stamp = {1, {0}};
    stamp.at.part[1] = (uint16_t)count;
    return (uint32_t)(stamp.at.whole >> 16) + stamp.kind;
}
