# Wireless routing

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Switch image paths](../tours/Routing.md)

These controls use the KJNodes Set and Get variables in [wireless.json](../../workflows/wireless.json). In the starting graph the label is on and the inverted version is off.

[Get All Active](#get-all-active) · [Get First](#get-first) · [Mode Bridge Set and Fast Mode Toggle](#mode-bridge-set-and-fast-mode-toggle) · [Mode Bridge Get](#mode-bridge-get) · [Get All Active shared chain](#get-all-active-shared-chain) · [Get All Active member options](#get-all-active-member-options) · [IF A Else B](#if-a-else-b)

## Get All Active

The three outputs stay separate until **Any Multi-Switch** picks the first available value. Turn **Daylight** on to see the inverted image. Turn both branches off to get the untouched plate.

[![Get All Active with numbered notes for List the candidates, Keep the order, Pick a result](../images/controls/get-all-active.webp)](../images/controls/get-all-active.webp)

<details>
<summary>Read the numbered notes for Get All Active</summary>

1. **List the candidates**　Filter by IMAGE. Add the latest edit first, the earlier edit next and the original last.
2. **Keep the order**　Connect each output to its own input. Daylight goes to any_1, Labelled to any_2 and Plate to any_3.
3. **Pick a result**　The switch skips unavailable values. Here Daylight is muted, so Labelled reaches the preview.

</details>

## Get First

Use this getter for one value when the enabled setters decide the result. If the selected producer later returns `None`, the output stays empty. For a fallback based on the actual value, use [Get All Active](#get-all-active) with a switch.

[![Get First with numbered notes for One output, Type filter, Priority](../images/controls/get-first.webp)](../images/controls/get-first.webp)

<details>
<summary>Read the numbered notes for Get First</summary>

1. **One output**　The browser resolves the first active, connected setter and sends that producer to the queue.
2. **Type filter**　Choose IMAGE to limit the list to picture variables. Set var_count to the number you want to check.
3. **Priority**　Look for Labelled first. If that setter is muted, this getter tries Plate next.

</details>

## Mode Bridge Set and Fast Mode Toggle

Place one **Mode Bridge Set** per control beside **Fast Mode Toggle**. Connect their `oc` outputs to the toggle. In [studio.json](../../workflows/studio.json) the same pattern controls four optional paths.

[![Mode Bridge Set and Fast Mode Toggle with numbered notes for Name a control, Wire each row, Test the switch](../images/controls/mode-bridge-set-and-fast-mode-toggle.webp)](../images/controls/mode-bridge-set-and-fast-mode-toggle.webp)

<details>
<summary>Read the numbered notes for Mode Bridge Set and Fast Mode Toggle</summary>

1. **Name a control**　Give the first bridge the name Add label. Use the same name on its Get in the other group.
2. **Wire each row**　The second Set controls Daylight independently. Both wires stay inside the control group.
3. **Test the switch**　Green means active. Red means muted. Toggle a row and queue to inspect the new result.

</details>

## Mode Bridge Get

Connect the KJNodes setter you want to control to the matching **Mode Bridge Get**. The bridge name and the variable name serve different purposes.

[![Mode Bridge Get with numbered notes for Picture variable, Control connection, Controlled node, Bridge name](../images/controls/mode-bridge-get.webp)](../images/controls/mode-bridge-get.webp)

<details>
<summary>Read the numbered notes for Mode Bridge Get</summary>

1. **Picture variable**　The lettering node feeds Set_Labelled. Use Labelled to retrieve the finished image elsewhere.
2. **Control connection**　Connect the setter to this bridge in the same group. The bridge transmits its mode change to the setter.
3. **Controlled node**　The row names the target. Here it is the setter for the labelled plate.
4. **Bridge name**　Choose Add label to pair with the Set in the control group. Try muting that row on Fast Mode Toggle.

</details>

## Get All Active shared chain

Select two **Get All Active** nodes, right-click one and choose **Sync chain → Create from selected getters**. To revise the order later, open **Edit shared chain**. Try this on a copy of the wireless example with a second getter.

[![Get All Active shared chain with numbered notes for Chain name, Priority order, Check both getters, Apply](../images/controls/get-all-active-shared-chain.webp)](../images/controls/get-all-active-shared-chain.webp)

<details>
<summary>Read the numbered notes for Get All Active shared chain</summary>

1. **Chain name**　Give the shared list a name you will recognize. These two getters share Sign layers.
2. **Priority order**　Enter one variable per line. Move a line to change priority or add a new candidate.
3. **Check both getters**　The first starts at Daylight. The second starts at Labelled and gets only the last two entries.
4. **Apply**　Check the preview before applying. Cancel closes the dialog without changing the graph.

</details>

## Get All Active member options

Right-click a linked getter and choose **Sync chain → Member options**. Use this when one stage needs only a portion of the shared list.

[![Get All Active member options with numbered notes for Starting variable, Exclusions, Review the change](../images/controls/get-all-active-member-options.webp)](../images/controls/get-all-active-member-options.webp)

<details>
<summary>Read the numbered notes for Get All Active member options</summary>

1. **Starting variable**　Start this member at Labelled to skip Daylight. The shared order stays the same.
2. **Exclusions**　Tick a variable to omit it from just this getter, even when it follows the starting variable.
3. **Review the change**　Compare the proposed lists. Getter 17 still has three choices and getter 21 has two.

</details>

## IF A Else B

Use this when a condition should decide which branch runs. A Boolean false selects B. For other types only `None` counts as false, so a numeric zero still selects A. [Check the list behavior](../Workflows.md#routing-and-controls).

[![IF A Else B with numbered notes for Selected output, Boolean, Purge VRAM](../images/controls/if-a-else-b.webp)](../images/controls/if-a-else-b.webp)

<details>
<summary>Read the numbered notes for IF A Else B</summary>

1. **Selected output**　Only the chosen branch runs. If that input is open, the output is empty.
2. **Boolean**　True selects on_true. False selects on_false. Try connecting two distinct strings and compare the output.
3. **Purge VRAM**　Enable this to unload models after the selected input is ready. It runs once per switch in a queue.

</details>

[↑ Wireless routing](#wireless-routing)　·　[All node previews](../Visual_Tour.md)　·　[Next · Images, layers and selections →](Images.md)
