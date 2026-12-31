"use client";
import {use} from "react";
import {Atlas} from "@/components/atlas";
import {TaskDetail} from "@/components/task-detail";
export default function Page({params}:{params:Promise<{id:string}>}){const{id}=use(params);return <Atlas>{auth=><TaskDetail id={id} auth={auth}/>}</Atlas>}
