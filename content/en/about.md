---
title: "About"
translationKey: "about"
layout: "about"
lead: "MCTN, the Computer Networks Research Group, is part of the Department of Computer Engineering, Faculty of Engineering, Bu-Ali Sina University."
# Facts beside the introduction, in order. Each row has a label and a value. Instead of typing a value, "from" fills it
# from the site: department and faculty (the site params of that name in hugo.toml), faculty_count (the number of
# current faculty members) or areas_count (the number of research areas). "value" is plain text; with "from" it is
# added after the filled-in value. A row with no value is left out.
facts:
  - label: "Department"
    from: "department"
  - label: "Faculty"
    from: "faculty"
  - label: "Members"
    from: "faculty_count"
    value: "MSc and PhD students"
  - label: "Research areas"
    from: "areas_count"
# Laboratories and testbeds, in order. "text" shows on this page and "short" is the one-line version for the home page.
# remote: true marks a lab the group uses from a distance. "url" is the lab's website (leave "" for no link).
# "tools" are software names, shown as tags.
labs:
  - title: "Network research laboratory"
    text: "Research workspace for the group’s graduate students (MSc and PhD)."
    short: "Research workspace for graduate students"
    remote: false
    url: ""
    tools: []
  - title: "IoT testbed in France"
    text: "The group has access to an Internet of Things laboratory in France and runs its simulations and experiments on it remotely."
    short: "Remote access for running simulations and experiments"
    remote: true
    url: ""
    tools: []
  - title: "Network and security laboratory"
    text: "Hosts the hands-on networking and security courses for undergraduate students."
    short: "Hands-on networking and security courses for undergraduates"
    remote: false
    url: ""
    tools: []
  - title: "Software platforms"
    text: "The Mininet emulator, the ONOS controller and the BMv2 software switch."
    short: "Mininet, ONOS and BMv2"
    remote: false
    url: ""
    tools: ["Mininet", "ONOS", "BMv2"]
---
The Computer Networks Research Group brings together the faculty members and graduate students in computer networks at the Department of Computer Engineering, Bu-Ali Sina University.

Its members work in five research areas, and most of the group’s research is implemented and evaluated on its testbeds.
