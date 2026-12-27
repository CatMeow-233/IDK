#include "w.h"
#include <stdio.h>
#include <string.h>
struct reader { const char *at; };
struct writer { char *at, *end; };
static int word(struct reader *from, char *to, size_t size)
{
    size_t length = 0;
    while (*from->at == ' ') {
        from->at++;
    }
    while (*from->at != 0 && *from->at != ' ' && length + 1 < size) {
        to[length++] = *from->at++;
    }
    to[length] = 0;
    return length > 0;
}
static void add(struct writer *to, const char *text)
{
    int size = (int)(to->end - to->at), used = snprintf(to->at, (size_t)size, "%s", text);
    to->at += used < size ? used : size - 1;
}
int w_tidy(struct w_command *command, const char *text)
{
    char *words[2];
    struct reader from = {command->line};
    struct writer to = {command->out, command->out + sizeof command->out};
    strcpy(command->line, text);
    for (command->count = 0; command->count < 2; command->count++) {
        words[command->count] = command->words[command->count];
        if (!word(&from, words[command->count], sizeof command->words[0])) {
            break;
        }
    }
    *to.at = 0;
    for (int i = 0; i < command->count; i++) {
        add(&to, i > 0 ? " " : "");
        add(&to, words[i]);
    }
    return (int)strlen(command->out);
}
