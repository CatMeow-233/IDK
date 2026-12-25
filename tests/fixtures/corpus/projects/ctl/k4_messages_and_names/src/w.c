#include <stdio.h>
#include <string.h>
#include "w.h"
struct note {
    char *text;
    int level;
};
static char *names[] = {"info", "warning", "error"};
static char *last = "nothing yet";
static void w_log(char *text, int level)
{
    struct note note = {text, level};
    last = note.text;
    fputs(note.text, stderr);
}
static void w_end(char *text, size_t length)
{
    text[length] = 0;
}
char *w_name(int level)
{
    if (level < 0 || level >= (int)(sizeof names / sizeof names[0]))
        return "unknown";
    return names[level];
}
int w_cut(char *line)
{
    char *blank = strchr(line, ' ');
    if (blank == 0) {
        w_log("no blank\n", 1);
        return (int)strlen(line);
    }
    if (blank == line)
        w_log("empty word\n", 2);
    w_end(line, (size_t)(blank - line));
    return last[0] == 0 ? -1 : (int)(blank - line);
}
